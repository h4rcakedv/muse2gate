"""Separate Muse's streamed prose from its tool calls."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

_OPEN = "<muse_tool"
_CLOSE = "</muse_tool>"
# Models sometimes close the call with Anthropic-style XML tags instead of
# </muse_tool> (seen live 2026-12-22: a WorkBuddy task ended empty because
# the call closed with </atem:parameter>). Accept those closers too.
_CLOSES = (
    _CLOSE,
    '</atem:parameter>',
    '</atem:invoke>',
    '</atem:function_calls>',
    '</function_calls>',
)
_OPEN_TAG = re.compile(r"""<muse_tool\s+name\s*=\s*(['"])([^\s<>"']+)\1\s*>""")
_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.IGNORECASE | re.DOTALL)
_FENCES = ("```", "~~~")


@dataclass
class ParsedToolCall:
    name: str
    arguments: dict[str, Any]
    raw: str


@dataclass
class ParseChunk:
    visible_text: str
    tool_calls: list[ParsedToolCall]


def _partial_prefix(text: str, tag: str) -> int:
    for length in range(min(len(tag) - 1, len(text)), 0, -1):
        if text.endswith(tag[:length]):
            return length
    return 0


def _partial_prefix_any(text: str, tags: tuple[str, ...]) -> int:
    return max((_partial_prefix(text, tag) for tag in tags), default=0)


def _fence_start(text: str) -> tuple[int, str] | None:
    found: tuple[int, str] | None = None
    for marker in _FENCES:
        index = text.find(marker)
        if index >= 0 and (found is None or index < found[0]):
            found = (index, marker)
    return found


def _tool_arguments(body: str) -> dict[str, Any]:
    payload = body.strip()
    if fence := _FENCE.fullmatch(payload):
        payload = fence[1]
    try:
        arguments = json.loads(payload)
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be a JSON object.")
        return arguments
    except (ValueError, RecursionError) as exc:
        return {"_parse_error": str(exc), "_raw": body}


class StreamingToolParser:
    def __init__(self) -> None:
        self._buffer = ""
        self._opening = ""
        self._name = ""
        self._body: list[str] = []
        self._fence = ""
        self._fence_extend = False

    def feed(self, delta: str) -> ParseChunk:
        visible: list[str] = []
        calls: list[ParsedToolCall] = []
        self._buffer += delta
        while self._buffer:
            if self._opening:
                found = [(self._buffer.find(tag), tag) for tag in _CLOSES]
                found = [(index, tag) for index, tag in found if index >= 0]
                if not found:
                    self._hold_any(_CLOSES, self._body)
                    break
                end, close_tag = min(found)
                self._body.append(self._buffer[:end])
                body = "".join(self._body)
                # Normalize raw to the canonical closer for downstream checks.
                calls.append(
                    ParsedToolCall(self._name, _tool_arguments(body), self._opening + body + _CLOSE)
                )
                self._buffer = self._buffer[end + len(close_tag) :]
                self._opening = self._name = ""
                self._body.clear()
                continue
            if self._fence:
                if self._fence_extend:
                    char = self._fence[0]
                    extra = 0
                    while extra < len(self._buffer) and self._buffer[extra] == char:
                        extra += 1
                    if extra:
                        visible.append(self._buffer[:extra])
                        self._fence += char * extra
                        self._buffer = self._buffer[extra:]
                    if not self._buffer:
                        break
                    self._fence_extend = False
                end = self._buffer.find(self._fence)
                if end < 0:
                    self._hold_suffix(self._fence, visible)
                    break
                cut = end + len(self._fence)
                visible.append(self._buffer[:cut])
                self._buffer = self._buffer[cut:]
                self._fence = ""
                self._fence_extend = False
                continue

            start = self._buffer.find(_OPEN)
            fence = _fence_start(self._buffer)
            if fence is not None and (start < 0 or fence[0] < start):
                index, marker = fence
                visible.append(self._buffer[:index])
                self._buffer = self._buffer[index:]
                char = marker[0]
                run = 0
                while run < len(self._buffer) and self._buffer[run] == char:
                    run += 1
                visible.append(self._buffer[:run])
                self._buffer = self._buffer[run:]
                self._fence = char * run
                self._fence_extend = not self._buffer
                continue
            if start < 0:
                self._hold_any((_OPEN, *_FENCES), visible)
                break
            visible.append(self._buffer[:start])
            self._buffer = self._buffer[start:]
            if len(self._buffer) == len(_OPEN):
                break
            if not self._buffer[len(_OPEN)].isspace():
                visible.append(_OPEN)
                self._buffer = self._buffer[len(_OPEN) :]
                continue

            end = self._buffer.find(">", len(_OPEN))
            next_start = self._buffer.find("<", len(_OPEN))
            if next_start >= 0 and (end < 0 or next_start < end):
                # An interrupted opening can be followed immediately by a retry.
                self._buffer = self._buffer[next_start:]
                continue
            if end < 0:
                break
            opening = self._buffer[: end + 1]
            self._buffer = self._buffer[end + 1 :]
            if match := _OPEN_TAG.fullmatch(opening):
                self._opening = opening
                self._name = match[2]
            else:
                visible.append(opening)
        return ParseChunk("".join(visible), calls)

    def _hold_suffix(self, tag: str, output: list[str]) -> None:
        stop = len(self._buffer) - _partial_prefix(self._buffer, tag)
        if stop:
            output.append(self._buffer[:stop])
        self._buffer = self._buffer[stop:]

    def _hold_any(self, tags: tuple[str, ...], output: list[str]) -> None:
        stop = len(self._buffer) - _partial_prefix_any(self._buffer, tags)
        if stop:
            output.append(self._buffer[:stop])
        self._buffer = self._buffer[stop:]

    def flush(self) -> ParseChunk:
        # A bare prefix (e.g. a trailing '<' in prose) is literal at EOF. An
        # unfinished tool tag/body is dropped and cannot become an executable call.
        if self._fence:
            text = self._buffer
        else:
            text = "" if self._opening or self._buffer.startswith(_OPEN) else self._buffer
        self._buffer = self._opening = self._name = self._fence = ""
        self._fence_extend = False
        self._body.clear()
        return ParseChunk(text, [])
