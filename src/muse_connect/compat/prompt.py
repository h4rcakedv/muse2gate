"""Flatten API history and translate Muse's text tool protocol."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from uuid import uuid4

from jsonschema.protocols import Validator

from muse_connect.acp.parser import StreamingToolParser
from muse_connect.compat.audit import redacted_log
from muse_connect.compat.schema import (
    CompatCall,
    CompatError,
    CompatImage,
    CompatMessage,
    CompatRequest,
    CompatResult,
    CompatToolResult,
    digest,
    estimate_tokens,
    json_text,
    load_json,
)
from muse_connect.compat.tool_validation import InvalidToolReply, violations
from muse_connect.i18n import t
from muse_connect.models import Attachment, AttachmentKind


def _TRUNCATED():
    return t('m0234')


def _TOOL_TRUNCATED():
    return t('m0002')


_RESULT_LIMIT = 12_000


def _NO_TOOLS():
    return t('m0726')


_TOOL_END = "</muse_tool>"
# Alternate closers the model sometimes emits; see acp/parser.py.
_TOOL_END_RE = re.compile(
    r"(</(?:muse_tool|atem:parameter|atem:invoke|atem:function_calls|function_calls)>)"
)


def TOOL_NUDGE():
    return t('m0316')


def _REPEAT_HINT():
    return t('m0003')


_EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp"}
_PLAN_ONLY = re.compile(
    r"(?:\bI(?:'ll| will| am going to)\b|\bI'm going to\b|\bLet me\b"
    r"|\b(?:Checking|Creating|Updating|Writing|Reading|Running|Searching"
    r"|Looking|Loading|Applying|Verifying|Inspecting|Fetching|Gathering|Reviewing)\b"
    r"|我先|我来|我这就|让我|接下来|现在开始|将要|即将|马上|稍等|稍候"
    r"|正在(?:读取|查看|检查|整理|汇总|分析|执行|运行|获取|收集|扫描|处理|加载|准备))"
    r"|\b(?:saya|aku) (?:akan|cek|periksa|lihat|baca|buat|jalankan|mulai)\b"
    r"|\b(?:sebentar|tunggu sebentar|sedang (?:membaca|memeriksa|mengecek|menyiapkan|memuat))\b",
    re.IGNORECASE,
)
_PLAN_LIMIT = 1200
_DODGE_LIMIT = 4000
_NO_LOCAL_ACCESS = re.compile(
    r"(?:我(?:这边|这里)?[^。！？\n]{0,6}?"
    r"(?:读不到|看不到|没法(?:直接)?(?:读|读取|访问|获取|查看)"
    r"|无法(?:直接)?(?:读|读取|访问|获取|查看)|没有(?:办法|权限|能力)[^。！？\n]{0,4}?(?:读|读取|访问|获取|查看)))"
    r"|(?:读不到|看不到|无法访问|没法访问)[^。！？\n]{0,8}?(?:你(?:的)?)?(?:本机|电脑|机器|设备|本地环境)"
    r"|(?:只能|仅能)(?:看到|获取|拿到)[^。！？\n]{0,6}?(?:会话|对话|上下文|提示词)"
    r"|\bI (?:can(?:no|')t|cannot|don't have|do not have)\b[^.\n]{0,50}?\b(?:access|read|see)\b"
    r"[^.\n]{0,30}?\b(?:your|this machine|local machine|the local)\b"
    r"|\b(?:I'm|I am) (?:unable|not able) to (?:access|read|see)\b"
    r"|\b(?:saya|aku) (?:tidak|tak|nggak|gak|enggak) (?:bisa|dapat|mampu) (?:langsung )?(?:mengakses|membaca|melihat)\b"
    r"|\btidak (?:bisa|dapat) (?:langsung )?(?:mengakses|membaca|melihat)[^.\n]{0,40}?(?:perangkat|komputer|mesin|lokal)\b",
    re.IGNORECASE,
)
_HAND_OFF = re.compile(
    r"(?:请|你|麻烦|需要你)[^。！？\n]{0,10}?(?:在|用|打开|到)[^。！？\n]{0,10}?"
    r"(?:本机|本地|终端|命令行|PowerShell|CMD|cmd|Windows|电脑上)[^。！？\n]{0,12}?(?:运行|执行|敲)"
    r"|(?:把|将)[^。！？\n]{0,8}?(?:输出|结果|回显)[^。！？\n]{0,6}?(?:贴|发|粘|回)"
    r"|\b(?:run|execute) (?:it|this|that|the command)\b[^.\n]{0,24}?(?:yourself|in your \w+)"
    r"|\b(?:you'll|you will|you need to) (?:run|execute)\b"
    r"|\b(?:jalankan|eksekusi|ketik) (?:perintah )?(?:ini|itu)? ?(?:di|pada) (?:terminal|komputer|perangkat|mesin)(?:mu| kamu| anda)?\b"
    r"|\b(?:silakan|tolong) (?:jalankan|eksekusi)\b[^.\n]{0,40}?(?:terminal|komputer|lokal)\b",
    re.IGNORECASE,
)
_PASTE_BACK = re.compile(
    r"(?:贴|发|粘)(?:回来|给我|过来)|paste (?:it|the output|the result)s? back"
    r"|(?:tempel|kirim|salin)(?:kan)? (?:kembali|hasilnya|outputnya|ke sini)",
    re.I,
)
_LOG = logging.getLogger(__name__)


def looks_like_plan(text: str) -> bool:
    """Whether a reply with no tool call reads as an announcement instead of an answer."""
    body = text.strip()
    if not body or len(body) > _PLAN_LIMIT or "```" in body:
        return False
    return _PLAN_ONLY.search(body) is not None


def looks_like_dodge(text: str) -> bool:
    """Whether a reply hands an actionable step back to the user instead of calling a tool."""
    body = text.strip()
    if not body or len(body) > _DODGE_LIMIT:
        return False
    if _NO_LOCAL_ACCESS.search(body):
        return True
    return _HAND_OFF.search(body) is not None and _PASTE_BACK.search(body) is not None


@dataclass(frozen=True, slots=True)
class ToolPolicy:
    request: CompatRequest
    enabled: bool
    validators: dict[str, Validator] = field(default_factory=dict)
    output_validator: Validator | None = None

    @property
    def names(self) -> set[str]:
        if not self.enabled or self.request.tool_choice.mode == "none":
            return set()
        choice = self.request.tool_choice.name
        return {tool.name for tool in self.request.tools if not choice or tool.name == choice}

    @property
    def action_expected(self) -> bool:
        """Whether the client sent tools and no tool has run yet in this task."""
        if not self.names:
            return False
        last_user = -1
        for index, message in enumerate(self.request.messages):
            if message.role == "user" and not any(
                isinstance(part, CompatToolResult) for part in message.parts
            ):
                last_user = index
        if last_user < 0:
            return not any(
                isinstance(part, CompatToolResult)
                for message in self.request.messages
                for part in message.parts
            )
        return not any(
            isinstance(part, CompatToolResult)
            for message in self.request.messages[last_user + 1 :]
            for part in message.parts
        )

    @property
    def requires_call(self) -> bool:
        """Whether tool_choice demands a call that the reply must contain."""
        if not self.names:
            return False
        choice = self.request.tool_choice
        return bool(choice.name) or choice.mode == "required"

    def output_instructions(self) -> str:
        fmt = self.request.response_format
        if fmt.kind == "json_object":
            return (
                t('m0727')
            )
        if fmt.kind == "json_schema":
            return (
                t('m0728', arg0=fmt.name, arg1=json_text(fmt.schema))
            )
        return ""

    def preamble(self) -> str:
        names = self.names
        output = self.output_instructions()
        if not names:
            return output
        lines = [
            t('m0481'),
            '<muse_tool name="NAME">JSON_OBJECT</muse_tool>',
            t('m0503'),
        ]
        if self.request.tool_choice.name:
            lines.append(t('m0723', arg0=self.request.tool_choice.name))
        elif self.request.tool_choice.mode == "required":
            lines.append(t('m0724'))
        else:
            lines.append(
                t('m1154')
            )
        lines.append(
            t('m1105')
        )
        if not self.request.parallel_tool_calls:
            lines.append(t('m0725'))
        for tool in self.request.tools:
            if tool.name not in names:
                continue
            lines.append(
                f"- {tool.name}: {tool.description}\n  JSON Schema: {json_text(tool.schema)}"
            )
        if output:
            lines.append(output)
        return "\n".join(lines)

    def parse_structured(self, text: str) -> tuple[object, str]:
        body = text.strip()
        if fence := re.fullmatch(
            r"```(?:json)?\s*(.*?)\s*```", body, flags=re.IGNORECASE | re.DOTALL
        ):
            body = fence[1].strip()
        try:
            value = load_json(body)
        except (ValueError, RecursionError):
            return None, t('m0441')
        fmt = self.request.response_format
        if fmt.kind == "json_object" and not isinstance(value, dict):
            return None, t('m0442')
        if self.output_validator is not None:
            failures = violations(self.output_validator, value)
            if failures:
                return None, t('m0076', arg0=', '.join(failures[:4]))
        return value, ""

    def structured_repair_prompt(self, issue: str) -> str:
        fmt = self.request.response_format
        if fmt.kind == "json_object":
            requirement = t('m0427')
        else:
            requirement = (
                t('m0428', arg0=fmt.name, arg1=json_text(fmt.schema))
            )
        return (
            t('m0324', arg0=issue, arg1=requirement)
        )


@dataclass(frozen=True, slots=True)
class PromptChunk:
    text: str
    attachments: tuple[Attachment, ...] = ()
    essential: bool = False
    preamble: bool = False

    def shortened(self, limit: int) -> PromptChunk | None:
        if self.attachments or self.preamble:
            return None
        label, newline, body = self.text.partition("\n")
        room = limit - len(label) - len(newline)
        if newline and room > 0:
            return PromptChunk(label + newline + body[:room])
        return None


def _is_pure_user_turn(message: CompatMessage) -> bool:
    return message.role == "user" and not any(
        isinstance(part, CompatToolResult) for part in message.parts
    )


def _call_streaks(messages: tuple[CompatMessage, ...]) -> dict[str, int]:
    """Map each tool result to how many identical calls ran in a row before it."""
    arguments: dict[str, tuple[str, str]] = {}
    streaks: dict[str, int] = {}
    previous: tuple[str, str] | None = None
    count = 0
    for message in messages:
        if _is_pure_user_turn(message):
            arguments.clear()
            previous = None
            count = 0
        for part in message.parts:
            if isinstance(part, CompatCall):
                arguments[part.id] = (part.name, part.arguments)
                continue
            if not isinstance(part, CompatToolResult):
                continue
            key = arguments.get(part.call_id) or (part.name, "")
            count = count + 1 if key == previous else 1
            previous = key
            streaks[part.call_id] = count
    return streaks


def _tail_repeat_streak(messages: tuple[CompatMessage, ...]) -> int:
    arguments: dict[str, tuple[str, str]] = {}
    previous: tuple[str, str] | None = None
    count = 0
    for message in messages:
        if _is_pure_user_turn(message):
            arguments.clear()
            previous = None
            count = 0
        for part in message.parts:
            if isinstance(part, CompatCall):
                arguments[part.id] = (part.name, part.arguments)
                continue
            if not isinstance(part, CompatToolResult):
                continue
            key = arguments.get(part.call_id) or (part.name, "")
            count = count + 1 if key == previous else 1
            previous = key
    return count


def _format_result(
    result: CompatToolResult, tool_names: dict[str, str], streak: int = 0
) -> str:
    status = "ERROR" if result.is_error else "OK"
    name = result.name or tool_names.get(result.call_id, "tool")
    output = result.output or t('m1176')
    if len(output) > _RESULT_LIMIT:
        output = output[: _RESULT_LIMIT - len(_TOOL_TRUNCATED())] + _TOOL_TRUNCATED()
    hint = _REPEAT_HINT().format(count=streak) if streak > 1 else ""
    return f"[{status}] {name} ({result.call_id})\n{output}{hint}"


def _render_message(
    message: CompatMessage,
    tool_names: dict[str, str],
    image_count: int,
    *,
    essential: bool,
    streaks: dict[str, int] | None = None,
) -> tuple[list[PromptChunk], int]:
    chunks: list[PromptChunk] = []
    text: list[str] = []
    attachments: list[Attachment] = []

    def flush() -> None:
        if text:
            chunks.append(
                PromptChunk(f"{message.role}:\n" + "\n".join(text), tuple(attachments), essential)
            )
            text.clear()
            attachments.clear()

    for part in message.parts:
        if isinstance(part, str):
            text.append(part)
        elif isinstance(part, CompatToolResult):
            flush()
            chunks.append(
                PromptChunk(_format_result(part, tool_names, (streaks or {}).get(part.call_id, 0)))
            )
        elif isinstance(part, CompatCall):
            tool_names[part.id] = part.name
            text.append(t('m0231', arg0=part.name, arg1=part.id, arg2=part.arguments))
        elif part.mime_type is None:
            text.append(t('m0225'))
        else:
            image_count += 1
            filename = f"image-{image_count}.{_EXTENSIONS.get(part.mime_type, 'bin')}"
            attachments.append(
                Attachment(
                    kind=AttachmentKind.IMAGE,
                    data_b64=part.source,
                    mime_type=part.mime_type,
                    filename=filename,
                )
            )
            text.append(t('m0221', arg0=filename))
    flush()
    return chunks, image_count


@dataclass(slots=True)
class Transcript:
    request: CompatRequest
    policy: ToolPolicy
    system: list[PromptChunk] = field(init=False, default_factory=list)
    messages: list[list[PromptChunk]] = field(init=False, default_factory=list)
    streaks: dict[str, int] = field(init=False, default_factory=dict)
    max_repeat: int = field(init=False, default=0)
    preamble: str = field(init=False)

    def __post_init__(self) -> None:
        self.preamble = self.policy.preamble()
        self.streaks = _call_streaks(self.request.messages)
        self.max_repeat = _tail_repeat_streak(self.request.messages)
        if self.request.system:
            self.system.append(PromptChunk(f"system:\n{self.request.system}"))
        first = self.request.leading_system_count
        latest_user = next(
            (
                i
                for i in range(len(self.request.messages) - 1, -1, -1)
                if self.request.messages[i].role == "user"
                and any(
                    isinstance(part, (str, CompatImage)) for part in self.request.messages[i].parts
                )
            ),
            -1,
        )
        tool_names: dict[str, str] = {}
        image_count = 0
        for i, message in enumerate(self.request.messages):
            chunks, image_count = _render_message(
                message,
                tool_names,
                image_count,
                essential=i == latest_user,
                streaks=self.streaks,
            )
            self.messages.append(chunks)
            if i < first:
                self.system.extend(chunks)

    @property
    def tools_hash(self) -> str:
        return digest(self.preamble)

    def _full(self, *, reset_tools: bool = False) -> list[PromptChunk]:
        first = self.request.leading_system_count
        preamble = self.preamble or (_NO_TOOLS() if reset_tools else "")
        tools = [PromptChunk(preamble, preamble=True)] if preamble else []
        return [
            *self.system,
            *tools,
            *self._message_chunks(first),
        ]

    def _message_chunks(self, start: int) -> list[PromptChunk]:
        chunks = [chunk for group in self.messages[start:-1] for chunk in group]
        if start < len(self.messages):
            chunks.extend(PromptChunk(f"context:\n{text}") for text in self.request.context)
            chunks.extend(self.messages[-1])
        return chunks

    def input_tokens(self) -> int:
        chunks = self._full()
        return estimate_tokens("\n\n".join(chunk.text for chunk in chunks))

    def payload(
        self,
        limit: int,
        *,
        start: int | None,
        tools_changed: bool = False,
        system_changed: bool = False,
    ) -> tuple[str, list[Attachment]]:
        if start is None:
            chunks = self._full(reset_tools=tools_changed)
        else:
            chunks = self._message_chunks(start)
            if not chunks:
                raise CompatError(t('m0974'))
            if tools_changed:
                chunks.insert(0, PromptChunk(self.preamble or _NO_TOOLS(), preamble=True))
            if system_changed:
                chunks[:0] = self.system
        if sum(len(chunk.text) + 2 for chunk in chunks) - 2 > limit:
            chunks = _fit(chunks, limit)
        return "\n\n".join(chunk.text for chunk in chunks), [
            attachment for chunk in chunks for attachment in chunk.attachments
        ]


def _fit(chunks: list[PromptChunk], limit: int) -> list[PromptChunk]:
    # Keep the latest user message intact, then the tool contract if it fits,
    # then as much recent context as possible. Emit the retained blocks in order.
    remaining = limit - len(_TRUNCATED())
    kept: dict[int, PromptChunk] = {}
    for i, chunk in enumerate(chunks):
        if chunk.essential:
            kept[i] = chunk
            remaining -= len(chunk.text) + 2
    if remaining < 0:
        raise CompatError(t('m0685'))
    for i, chunk in enumerate(chunks):
        if chunk.preamble and len(chunk.text) + 2 <= remaining:
            kept[i] = chunk
            remaining -= len(chunk.text) + 2
    for i in range(len(chunks) - 1, -1, -1):
        if i in kept or remaining <= 2:
            continue
        chunk = chunks[i]
        if len(chunk.text) + 2 <= remaining:
            kept[i] = chunk
            remaining -= len(chunk.text) + 2
        elif shortened := chunk.shortened(remaining - 2):
            kept[i] = shortened
            remaining = 0
    return [PromptChunk(_TRUNCATED()), *(kept[i] for i in sorted(kept))]


def parse_reply(text: str, policy: ToolPolicy, input_tokens: int) -> CompatResult:
    allowed = policy.names
    output_tokens = estimate_tokens(text)
    if not allowed:
        return CompatResult((text,), input_tokens, output_tokens)
    parser = StreamingToolParser()
    parts: list[str | CompatCall] = []
    issues: list[str] = []
    accepted = 0
    dropped = False

    def append_text(value: str) -> None:
        if value:
            if parts and isinstance(parts[-1], str):
                parts[-1] += value
            else:
                parts.append(value)

    prefix = "toolu_" if policy.request.protocol == "anthropic" else "call_"
    # Feed up to each closing tag so the parser's separated calls and text
    # can be put back in wire order, including any rejected tags.
    # Split keeping the closer so prose that merely mentions an alternate
    # closer is fed back unchanged instead of rewritten to the canonical tag.
    sections = _TOOL_END_RE.split(text)
    for i in range(0, len(sections), 2):
        section = sections[i]
        closer = sections[i + 1] if i + 1 < len(sections) else ""
        parsed = parser.feed(section + closer)
        append_text(parsed.visible_text)
        for call in parsed.tool_calls:
            if call.name not in allowed:
                append_text(call.raw)
                continue
            broken = (
                "_parse_error" in call.arguments
                and call.arguments.get("_raw") == call.raw.partition(">")[2][: -len(_TOOL_END)]
            )
            arguments = None
            if not broken:
                try:
                    arguments = json_text(call.arguments)
                    arguments.encode("utf-8")
                except (ValueError, RecursionError):
                    arguments = None
            validator = policy.validators.get(call.name)
            if arguments is None and validator is None:
                append_text(call.raw)
                continue
            if accepted and not policy.request.parallel_tool_calls:
                dropped = True
                continue
            accepted += 1
            failures = (
                [t('m0418')] if arguments is None
                else violations(validator, call.arguments) if validator is not None
                else []
            )
            if failures:
                issues.append(t('m0845', arg0=accepted, arg1=', '.join(failures)))
            elif arguments is not None:
                parts.append(CompatCall(prefix + uuid4().hex, call.name, arguments))
    append_text(parser.flush().visible_text)
    if dropped:
        redacted_log(_LOG, logging.INFO, t('m0506'), policy.request.protocol)
    if issues:
        raise InvalidToolReply(issues)
    return CompatResult(tuple(parts) or ("",), input_tokens, output_tokens)


def assistant_history(result: CompatResult, request: CompatRequest) -> tuple[CompatMessage, ...]:
    if request.protocol == "openai":
        return (CompatMessage("assistant", (result.text, *result.calls)),)
    if request.protocol == "responses":
        return tuple(CompatMessage("assistant", (part,)) for part in result.parts)
    return (CompatMessage("assistant", result.parts),)
