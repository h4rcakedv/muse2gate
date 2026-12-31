"""FastAPI console, activity stream, and IM callbacks."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import mimetypes
import os
import shutil
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING, Any, Literal, cast
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from pydantic import BaseModel, Field, ValidationError
from starlette.datastructures import UploadFile

from muse_connect import __version__
from muse_connect.acp.context import THREAD_IDLE_AGE, AcpThreadRegistry, SessionMode
from muse_connect.acp.transport import create_muse_thread, delete_muse_thread, send_muse_prompt
from muse_connect.channels.base import ChannelRegistry
from muse_connect.compat import routes as compat_routes
from muse_connect.compat.engine import CompatEngine
from muse_connect.config import Settings
from muse_connect.core.diagnostics import MuseRequestError, failure_fields
from muse_connect.core.group_chat import GroupChatManager
from muse_connect.core.maintenance import cleanup_expired_media, save_uploads_checked
from muse_connect.core.router import MessageRouter
from muse_connect.core.settings_manager import RuntimeSettingsManager
from muse_connect.core.updater import OnlineUpdateManager, UpdateChecker
from muse_connect.i18n import (
    LANGUAGE_HEADER,
    normalize_language,
    render_activity_fields,
    reset_request_language,
    resolve_language,
    set_request_language,
    t,
    translate,
)
from muse_connect.media.tts import TTSClient, TTSConfigError, TTSError
from muse_connect.models import (
    AcpBridgeStatus,
    AcpRemoteThread,
    Attachment,
    ChannelStatus,
    ChannelType,
    ChatScope,
    MuseMailInfo,
    MuseMessage,
    MuseOverviewInfo,
    MuseReply,
    utc_now,
)
from muse_connect.muse.approvals import ApprovalReadError
from muse_connect.web.extras import (
    build_7day_stats,
    decrypt_backup_payload,
    diagnose_recent_approvals,
    encrypt_backup_payload,
    load_content_stock,
    save_content_stock,
)
from muse_connect.muse.base import MuseAuthError, MuseClient, MuseError
from muse_connect.proxy import (
    ProxyManager,
    ProxyRequiredError,
    ProxyUpdateRequest,
    ProxyValidationError,
)
from muse_connect.store import StateStore
from muse_connect.web.accounts import PRIMARY, AccountManager, account_id
from muse_connect.web.auth import StreamTicketStore, token_matches, verify_admin_request
from muse_connect.web.browser_login import BrowserLogins
from muse_connect.web.diagnostics import MAX_EVENTS, support_report
from muse_connect.web.group_chat import create_group_chat_router
from muse_connect.web.update import create_update_router

if TYPE_CHECKING:
    from muse_connect.channels.onebot_v11 import OneBotV11Adapter
    from muse_connect.core.push import PushConfigManager
    from muse_connect.media.stt import STTClient
    from muse_connect.muse.mock import MockMuseGateway
    from muse_connect.muse.watcher import MuseWatcher

_HEARTBEAT_SECONDS = 15.0
_LOG = logging.getLogger(__name__)


@dataclass
class AppContext:
    settings: Settings
    store: StateStore
    muse: MuseClient
    channels: ChannelRegistry
    router: MessageRouter
    watcher: MuseWatcher
    stt: STTClient | None = None
    tts: TTSClient | None = None
    onebot_adapter: OneBotV11Adapter | None = None
    proxy_manager: ProxyManager | None = None
    started_at: datetime = field(default_factory=utc_now)
    acp_threads: dict[str, AcpRemoteThread] = field(default_factory=dict)
    push_manager: PushConfigManager | None = None
    settings_manager: RuntimeSettingsManager | None = None
    update_checker: UpdateChecker | None = None
    update_manager: OnlineUpdateManager | None = None
    group_chat: GroupChatManager | None = None


class _TokenRequest(BaseModel):
    token: str


class _CookieRequest(BaseModel):
    cookie: str
    expected_vm: str | None = None


class _TTSTestRequest(BaseModel):
    text: str = Field(default_factory=lambda: str(t("tts.test_text")))
    voice: dict[str, Any] | None = None


class _CreateChatRequest(BaseModel):
    title: str


class _ChatActionRequest(BaseModel):
    session_id: str
    action: Literal["rename", "pin", "unpin", "archive", "unarchive"]
    title: str = ""


class _AcpPromptRequest(BaseModel):
    text: str = ""
    mode: SessionMode = "local_coding"
    attachments: list[Attachment] = Field(default_factory=list)


class _AcpCleanupRequest(BaseModel):
    all: bool = False


class _SendRequest(BaseModel):
    text: str = ""
    session_id: str | None = None


class _PushSendRequest(BaseModel):
    text: str = ""
    channels: list[str] | None = None
    route_ids: list[str] | None = None
    include_prefix: bool = False
    target: dict[str, Any] | None = None


class _QQBotRecallRequest(BaseModel):
    message_id: str = Field(min_length=1, max_length=256)


class _QQBotRemoveMembersRequest(BaseModel):
    member_openids: list[str] = Field(min_length=1, max_length=100)


class _QQRemoveMembersRequest(BaseModel):
    member_ids: list[str] = Field(min_length=1, max_length=100)
    reject_add_request: bool = False


class _DecisionRequest(BaseModel):
    decision: str


class _LogSelection(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=MAX_EVENTS)


class _MockRequest(BaseModel):
    kind: Literal["proactive", "approval"]
    title: str = ""
    text: str = ""


def _path_inside(directory: Path, child: str) -> Path:
    try:
        path = (directory / child).resolve()
        if path.is_relative_to(directory):
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    raise HTTPException(404, t('m0643'))


def _attachment_json(attachment: Attachment, media_dir: Path) -> dict[str, Any]:
    url = attachment.url
    if attachment.local_path:
        try:
            path = Path(attachment.local_path).resolve()
            if path.parent == media_dir:
                url = "/api/media/" + quote(path.name, safe="")
        except (OSError, RuntimeError, ValueError):
            pass
    return {
        "kind": attachment.kind,
        "filename": attachment.filename,
        "mime_type": attachment.mime_type,
        "url": url,
    }


def _message_json(message: MuseMessage, media_dir: Path) -> dict[str, Any]:
    data = message.model_dump(mode="json", exclude={"raw", "attachments"})
    data["attachments"] = [_attachment_json(a, media_dir) for a in message.attachments]
    return data


def _reply_json(reply: MuseReply, media_dir: Path) -> dict[str, Any]:
    data = reply.model_dump(mode="json", exclude={"messages", "attachments"})
    data["messages"] = [_message_json(message, media_dir) for message in reply.messages]
    data["attachments"] = [_attachment_json(a, media_dir) for a in reply.attachments]
    return data


def _acp_gateway_error(exc: MuseError | ProxyRequiredError | ProxyValidationError) -> HTTPException:
    if isinstance(exc, MuseAuthError):
        return HTTPException(503, t('m0093'))
    error = exc.__cause__ if isinstance(exc, MuseError) else exc
    if isinstance(error, (ProxyRequiredError, ProxyValidationError)):
        return HTTPException(502, str(error))
    return HTTPException(502, t('m0150'))


def _save_uploads(
    files: list[UploadFile],
    directory: Path,
    *,
    max_file_bytes: int = 52428800,
    max_files: int = 10,
) -> list[Attachment]:
    return save_uploads_checked(
        files, directory, max_file_bytes=max_file_bytes, max_files=max_files
    )


async def _read_send(request: Request, context: AppContext) -> tuple[_SendRequest, list[Attachment]]:
    async def check_session(sid: str | None) -> None:
        # A disconnected tab may have missed an archive. Check before storing files.
        read_all = getattr(context.muse, "list_console_sessions", None)
        if sid and read_all and any(s.session_id == sid and s.archived for s in await read_all()):
            raise HTTPException(409, t('m0901'))

    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    try:
        if content_type == "application/json":
            body = _SendRequest.model_validate(await request.json())
            if not body.text.strip():
                raise HTTPException(400, t('m1022'))
            await check_session(body.session_id)
            return body, []
        if content_type == "multipart/form-data":
            async with request.form() as form:
                body = _SendRequest.model_validate(
                    {"text": form.get("text", ""), "session_id": form.get("session_id")}
                )
                files = form.getlist("files")
                if any(not isinstance(file, UploadFile) for file in files):
                    raise HTTPException(400, t('m1037'))
                if not body.text.strip() and not files:
                    raise HTTPException(400, t('m1022'))
                await check_session(body.session_id)
                directory = context.settings.media_dir
                saved = (
                    await run_in_threadpool(
                        save_uploads_checked,
                        files,
                        directory,
                        max_file_bytes=context.settings.upload_max_file_bytes,
                        max_files=context.settings.upload_max_files,
                    )
                    if files
                    else []
                )
                return body, saved
    except (ValidationError, ValueError) as exc:
        raise HTTPException(400, t('m0994')) from exc
    raise HTTPException(415, t('m0931'))


_WEBHOOK_MAX_BYTES = 2 * 1024 * 1024
_VERIFY_WINDOW_SECONDS = 60.0
_VERIFY_MAX_FAILURES = 10
_VERIFY_MAX_TRACKED_IPS = 4096


class _AuthVerifyLimiter:
    def __init__(
        self,
        *,
        max_failures: int = _VERIFY_MAX_FAILURES,
        window_seconds: float = _VERIFY_WINDOW_SECONDS,
        max_entries: int = _VERIFY_MAX_TRACKED_IPS,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.max_entries = max_entries
        self._failures: dict[str, deque[float]] = {}

    def _prune(self, now: float, *, reserve: int = 0) -> None:
        expired = [
            key
            for key, entries in self._failures.items()
            if not entries or now - entries[-1] > self.window_seconds
        ]
        for key in expired:
            self._failures.pop(key, None)
        limit = max(0, self.max_entries - reserve)
        while len(self._failures) > limit:
            self._failures.pop(next(iter(self._failures)))

    def check(self, source: str, now: float) -> None:
        self._prune(now, reserve=0 if source in self._failures else 1)
        entries = self._failures.get(source)
        if not entries:
            return
        while entries and now - entries[0] > self.window_seconds:
            entries.popleft()
        if not entries:
            self._failures.pop(source, None)
            return
        if len(entries) >= self.max_failures:
            raise HTTPException(429, t('m0489'))

    def record_failure(self, source: str, now: float) -> None:
        if source not in self._failures:
            self._prune(now, reserve=1)
        self._failures.setdefault(source, deque()).append(now)
        self._prune(now)

    def succeed(self, source: str, now: float) -> None:
        self._failures.pop(source, None)
        self._prune(now)


def _require_json_content_type(request: Request, raw_body: bytes) -> None:
    if not raw_body.strip():
        return
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "application/json":
        raise HTTPException(415, t('m0932'))


def _media_cleanup_directories(settings: Settings) -> list[Path]:
    directories = [settings.media_dir]
    for root_name in ("profiles", "mock-profiles"):
        root = settings.data_dir / root_name
        if root.is_dir():
            directories.extend(path for path in root.glob("*/media") if path.is_dir())
    return directories


async def _cleanup_media_once(settings: Settings) -> int:
    if settings.media_retention_hours <= 0:
        return 0
    removed = 0
    for directory in _media_cleanup_directories(settings):
        try:
            removed += await asyncio.to_thread(
                cleanup_expired_media,
                directory,
                retention_hours=settings.media_retention_hours,
            )
        except OSError:
            continue
    return removed


async def _read_limited_body(request: Request, max_bytes: int) -> bytes:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > max_bytes:
        raise HTTPException(413, t('m1006'))
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(413, t('m1006'))
        chunks.append(chunk)
    return b"".join(chunks)


async def _read_proxy_update(
    request: Request, *, optional: bool = False
) -> ProxyUpdateRequest | None:
    try:
        body = await request.body()
        _require_json_content_type(request, body)
        data = json.loads(body) if body.strip() else None
        if optional and (data is None or data == {}):
            return None
        return ProxyUpdateRequest.model_validate(data)
    except ValueError:
        # Request validation errors may include the input, including proxy credentials.
        raise HTTPException(400, t('m0989')) from None


async def _read_settings_payload(request: Request, *, optional: bool = False) -> dict[str, Any]:
    raw_body = await request.body()
    if optional and not raw_body.strip():
        return {}
    _require_json_content_type(request, raw_body)
    try:
        body = json.loads(raw_body)
    except ValueError:
        raise HTTPException(400, t('m0968')) from None
    if not isinstance(body, dict):
        raise HTTPException(400, t('m0968'))
    return body


async def _activity_stream(store: StateStore, language: str) -> AsyncIterator[str]:
    queue = store.subscribe_activities()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _HEARTBEAT_SECONDS
    try:
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                yield "event: ping\ndata: {}\n\n"
                deadline = loop.time() + _HEARTBEAT_SECONDS
                continue
            try:
                event = await asyncio.wait_for(queue.get(), timeout=remaining)
            except TimeoutError:
                continue
            # Pin rendering to the language this stream negotiated
            # (lang query / headers), not whatever is current later.
            token = set_request_language(language)
            try:
                title, detail = render_activity_fields(
                    event.title, event.detail, event.metadata
                )
            finally:
                reset_request_language(token)
            rendered = event.model_copy(update={"title": title, "detail": detail})
            yield f"event: activity\ndata: {rendered.model_dump_json()}\n\n"
    finally:
        store.unsubscribe_activities(queue)


class LanguageMiddleware:
    """Negotiate id/en per HTTP/WebSocket request.

    Precedence: ``X-Muse2Gate-Language`` header, then a validated
    ``?lang=id|en`` query (for SSE/WebSocket clients that cannot set
    headers), then ``Accept-Language`` q-values, then the configured
    system language, then Indonesian. Responses carry ``Content-Language``
    and ``Vary`` so caches key on the negotiated language.
    """

    def __init__(self, app: Any, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
        lang_values = query.get("lang") or []
        query_language = None
        if lang_values:
            query_language = normalize_language(lang_values[0])
            # Only the exact id/en forms are accepted on the query string.
            if lang_values[0].strip().lower() not in ("id", "en"):
                query_language = None
                await self._reject(scope, receive, send)
                return
        language = resolve_language(
            normalize_language(headers.get(LANGUAGE_HEADER.lower())) or query_language,
            headers.get("accept-language"),
            self.settings.language,
        )
        scope["muse2gate_language"] = language
        token = set_request_language(language)

        async def send_with_language(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                raw_headers = list(message.get("headers", []))
                names = {key.decode("latin-1").lower() for key, _ in raw_headers}
                if "content-language" not in names:
                    raw_headers.append((b"content-language", language.encode()))
                vary = "Accept-Language, " + LANGUAGE_HEADER
                existing = [
                    value.decode("latin-1")
                    for key, value in raw_headers
                    if key.decode("latin-1").lower() == "vary"
                ]
                if not any("accept-language" in value.lower() for value in existing):
                    raw_headers.append((b"vary", vary.encode()))
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_language)
        finally:
            reset_request_language(token)

    async def _reject(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        language = resolve_language(None, None, self.settings.language)
        if scope.get("type") == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        body = json.dumps(
            {"detail": translate("language.query_invalid", language)},
            ensure_ascii=False,
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 400,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-language", language.encode()),
                    (b"vary", ("Accept-Language, " + LANGUAGE_HEADER).encode()),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def create_app(
    context: AppContext,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
) -> FastAPI:
    compat = CompatEngine(context.settings, context.store, context.muse, context.router)
    proxy_manager = context.proxy_manager or ProxyManager(context.settings)
    accounts = AccountManager(context, proxy_manager, compat)
    browser_logins = BrowserLogins(accounts)
    stream_tickets = StreamTicketStore()
    settings = context.settings
    context.proxy_manager = proxy_manager
    push_manager = context.push_manager or context.router.push_manager
    settings_manager = context.settings_manager or RuntimeSettingsManager(settings)
    update_checker = context.update_checker or UpdateChecker(settings, proxy_manager)
    update_manager = context.update_manager or OnlineUpdateManager(
        settings, proxy_manager, checker=update_checker
    )
    group_chat = context.group_chat or GroupChatManager(accounts, context)
    context.settings_manager = settings_manager
    settings_manager.add_change_listener(accounts.settings_changed)

    async def update_settings_changed(changed: set[str]) -> None:
        if "update" in changed:
            update_manager.sync_background_checks()
        if "logging" in changed:
            from muse_connect.main import apply_logging_settings

            apply_logging_settings(settings)

    settings_manager.add_change_listener(update_settings_changed)
    context.update_checker = update_checker
    context.update_manager = update_manager
    context.group_chat = group_chat

    async def _media_cleanup_loop() -> None:
        while True:
            await asyncio.sleep(3600)
            if settings.muse_connect_mock:
                continue
            try:
                await _cleanup_media_once(settings)
            except OSError:
                continue

    @asynccontextmanager
    async def account_lifespan(app: FastAPI):
        async with compat.lifespan(lifespan)(app):
            await group_chat.initialize()
            update_manager.start_background_checks()
            cleanup_task = asyncio.create_task(_media_cleanup_loop(), name="media-cleanup")
            try:
                yield
            finally:
                cleanup_task.cancel()
                await asyncio.gather(cleanup_task, return_exceptions=True)
                update_manager.stop_background_checks()
                await group_chat.close()
                await browser_logins.close()
                await accounts.close()

    app = FastAPI(
        title="muse2gate",
        version=__version__,
        lifespan=account_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(LanguageMiddleware, settings=settings)
    app.state.context = context
    app.state.accounts = accounts
    app.state.group_chat = group_chat
    app.state.update_manager = update_manager
    app.state.stream_tickets = stream_tickets
    static_override = os.environ.get("MUSE_CONNECT_STATIC_DIR")
    static_dir = (
        Path(static_override) if static_override else Path(__file__).with_name("static")
    ).resolve()

    def require_admin(request: Request) -> None:
        verify_admin_request(request, settings)

    def require_stream_admin(request: Request) -> None:
        ticket = request.query_params.get("ticket", "")
        if ticket:
            path = request.url.path
            required_scope = (
                "backup_download"
                if path.startswith("/api/system/backups/") and path.endswith("/download")
                else "stream"
            )
            if stream_tickets.verify(ticket, scope=required_scope):
                return
        verify_admin_request(request, settings, allow_query_token=True)

    api = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])
    api.include_router(browser_logins.router())
    app.websocket("/api/browser-login/screen")(browser_logins.screen)

    async def selected(request: Request) -> AsyncIterator[AppContext]:
        async with accounts.use(
            account_id(request), stream=request.url.path == "/api/events"
        ) as active:
            started = monotonic()
            try:
                yield active
            except (MuseAuthError, ApprovalReadError):
                raise
            except (MuseError, ProxyRequiredError) as exc:
                # Record the operation only, never the URL, request body or SDK exception.
                path = request.url.path
                if path.endswith("/decide"):
                    code = "APPROVAL_DECIDE_FAILED"
                elif path == "/api/chat/send":
                    code = "CHAT_SEND_FAILED"
                elif path == "/api/chats/messages":
                    code = "HISTORY_FAILED"
                elif path.startswith("/api/chats"):
                    code = "SESSION_FAILED"
                elif path.startswith("/api/info/"):
                    code = "INFO_FAILED"
                else:
                    code = "MUSE_REQUEST_FAILED"
                await active.store.record_activity(
                    kind="system",
                    level="error",
                    title=t('m0626'),
                    channel="web",
                    metadata={
                        "code": code,
                        "duration_ms": round((monotonic() - started) * 1000),
                        **failure_fields(exc),
                    },
                )
                raise

    @api.post("/auth/stream-ticket")
    async def issue_stream_ticket(request: Request) -> dict[str, Any]:
        body = await _read_settings_payload(request, optional=True)
        if body.keys() - {"scope", "one_time"}:
            raise HTTPException(400, t('m0997'))
        scope = body.get("scope", "stream")
        if scope not in ("backup_download", "stream"):
            raise HTTPException(400, t('m0835'))
        one_time = body.get("one_time", False)
        if type(one_time) is not bool:
            raise HTTPException(400, t('m0258'))
        return {
            "ticket": stream_tickets.issue(scope=scope, one_time=one_time),
            "expires_in": int(stream_tickets.ttl_seconds),
        }

    @api.get("/accounts")
    async def list_accounts() -> dict[str, Any]:
        return {"accounts": await accounts.list()}

    @api.get("/account-routing")
    async def get_routing() -> dict:
        return accounts.routing.view()

    @api.put("/account-routing")
    async def set_routing(request: Request) -> dict:
        return await accounts.update_routing(await _read_settings_payload(request))

    @api.post("/accounts")
    async def add_account(request: Request) -> dict[str, Any]:
        # Read the body manually so validation errors never echo credentials.
        key = await accounts.save(await _read_settings_payload(request))
        return {"id": key, "accounts": await accounts.list()}

    @api.post("/accounts/{key}/{action}")
    async def manage_account(key: str, action: str, request: Request) -> dict[str, Any]:
        if action == "verify":
            await accounts.verify(key)
        elif action == "quota":
            await accounts.refresh(key)
        elif action == "yolo":
            enabled = (await _read_settings_payload(request)).get("enabled")
            await accounts.set_web_yolo(key, enabled)
        elif action == "rename":
            await accounts.rename(key, (await _read_settings_payload(request)).get("label"))
        elif action == "login":
            await accounts.save(await _read_settings_payload(request), key)
        elif action == "remove":
            if key == account_id(request):
                raise HTTPException(409, t('m0935'))
            await accounts.remove(key)
        else:
            raise HTTPException(404, t('m1091'))
        return {"id": key, "accounts": await accounts.list()}

    # The mock gateway starts with fresh chats each run. Keep its ownership
    # ledger in memory; real bridge IDs must survive a container restart.
    bridge_registry = (
        None if settings.muse_connect_mock else AcpThreadRegistry(settings.data_dir, "web-bridge")
    )
    acp_owned: set[str] = set()
    acp_busy: set[str] = set()

    @app.exception_handler(MuseAuthError)
    async def auth_error(_request: Request, _exc: MuseAuthError) -> JSONResponse:
        return JSONResponse(
            {"detail": t('m0094')}, status_code=401
        )

    @app.exception_handler(MuseError)
    async def gateway_error(_request: Request, exc: MuseError) -> JSONResponse:
        if isinstance(exc.__cause__, ProxyRequiredError):
            detail = str(exc.__cause__)
        elif isinstance(exc, MuseRequestError):
            detail = str(exc)
        else:
            detail = t('m0150')
        return JSONResponse({"detail": detail}, status_code=502)

    @app.exception_handler(ProxyRequiredError)
    async def proxy_required(_request: Request, exc: ProxyRequiredError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @app.get("/healthz")
    async def health() -> dict[str, Any]:
        return {
            "ok": True,
            "version": __version__,
            "mock_mode": settings.muse_connect_mock,
            "auth_required": bool(settings.admin_token),
        }

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        try:
            await context.store.ping()
        except Exception:
            return JSONResponse({"ok": False, "db": "error"}, status_code=503)
        return JSONResponse({"ok": True, "db": "ok", "version": __version__})

    def _metric_label(name: str, value: str) -> str:
        escaped = value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
        return f'{name}="{escaped}"'

    @app.get("/metrics", dependencies=[Depends(require_admin)])
    async def metrics() -> Response:
        lines: list[str] = []

        def add(
            name: str,
            kind: str,
            help_text: str,
            samples: list[tuple[str, str]] | None = None,
            scalar: str | None = None,
        ) -> None:
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} {kind}")
            if samples:
                for labels, value in samples:
                    lines.append(f"{name}{{{labels}}} {value}")
            elif scalar is not None:
                lines.append(f"{name} {scalar}")

        uptime = max(0.0, (utc_now() - context.started_at).total_seconds())
        add(
            "muse_connect_uptime_seconds",
            "gauge",
            "Process uptime in seconds.",
            scalar=f"{uptime:.3f}",
        )
        try:
            gateway = await context.muse.get_status()
        except Exception:
            gateway = None
        add(
            "muse_connect_gateway_connected",
            "gauge",
            "Whether the Muse gateway is connected.",
            scalar="1" if gateway and gateway.connected else "0",
        )
        add(
            "muse_connect_gateway_authenticated",
            "gauge",
            "Whether the Muse gateway is authenticated.",
            scalar="1" if gateway and gateway.authenticated else "0",
        )
        channel_rows = channel_statuses()
        add(
            "muse_connect_channel_enabled",
            "gauge",
            "Whether an IM channel is enabled.",
            [(_metric_label("channel", row.channel.value), "1" if row.enabled else "0") for row in channel_rows],
        )
        add(
            "muse_connect_channel_connected",
            "gauge",
            "Whether an IM channel is connected.",
            [(_metric_label("channel", row.channel.value), "1" if row.connected else "0") for row in channel_rows],
        )
        try:
            account_rows = await accounts.list()
        except Exception:
            account_rows = []
        add(
            "muse_connect_accounts_total",
            "gauge",
            "Total configured Muse accounts.",
            scalar=str(len(account_rows)),
        )
        add(
            "muse_connect_accounts_expired",
            "gauge",
            "Muse accounts with expired or rejected logins.",
            scalar=str(sum(1 for row in account_rows if row.get("expired"))),
        )
        quota_samples: list[tuple[str, str]] = []
        for row in account_rows:
            quota = row.get("quota")
            used = quota.get("used_percent") if isinstance(quota, dict) else None
            if (
                isinstance(used, (int, float))
                and not isinstance(used, bool)
                and math.isfinite(float(used))
            ):
                quota_samples.append(
                    (
                        _metric_label("account", str(row.get("id", ""))),
                        str(float(used)),
                    )
                )
        add(
            "muse_connect_account_quota_used_percent",
            "gauge",
            "Latest known weekly quota used percent per account.",
            quota_samples,
        )
        watchers = [ctx.watcher for ctx in accounts.im_contexts()]
        watched = sum(int(getattr(item, "watched_sessions_count", 0) or 0) for item in watchers)
        forwarded = sum(int(getattr(item, "forwarded_count", 0) or 0) for item in watchers)
        add(
            "muse_connect_watcher_watched_sessions",
            "gauge",
            "Sessions watched by active Muse watchers.",
            scalar=str(watched),
        )
        add(
            "muse_connect_watcher_forwarded_total",
            "counter",
            "Messages forwarded by Muse watchers.",
            scalar=str(forwarded),
        )
        engines = accounts.engines()
        add(
            "muse_connect_compat_requests_total",
            "counter",
            "Compatibility API requests.",
            scalar=str(sum(item.requests_total for item in engines)),
        )
        add(
            "muse_connect_compat_active_requests",
            "gauge",
            "Compatibility API requests currently in flight.",
            scalar=str(sum(item.active_requests for item in engines)),
        )
        add(
            "muse_connect_compat_errors_total",
            "counter",
            "Compatibility API requests that failed.",
            scalar=str(sum(item.errors_total for item in engines)),
        )
        add(
            "muse_connect_compat_rate_limited_total",
            "counter",
            "Compatibility API requests rejected by rate limits.",
            scalar=str(sum(item.rate_limited_total for item in engines)),
        )
        monitor = getattr(context.watcher, "approvals", None)
        pending = monitor.count if monitor is not None else None
        add(
            "muse_connect_pending_approvals",
            "gauge",
            "Pending Muse approvals known to the watcher.",
            scalar=str(pending or 0),
        )
        try:
            bindings = len(await context.store.list_bindings())
        except Exception:
            bindings = 0
        add(
            "muse_connect_active_bindings",
            "gauge",
            "Active IM conversation bindings.",
            scalar=str(bindings),
        )
        return Response(
            content="\n".join(lines) + "\n",
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    verify_limiter = _AuthVerifyLimiter()

    @app.post("/api/auth/verify")
    async def verify(request: Request, body: _TokenRequest) -> dict[str, bool]:
        source = request.client.host if request.client is not None else "unknown"
        now = monotonic()
        verify_limiter.check(source, now)
        try:
            if settings.admin_token:
                if not token_matches(body.token, settings.admin_token):
                    raise HTTPException(401, t('auth.invalid_admin_token'))
            else:
                verify_admin_request(request, settings)
        except HTTPException:
            verify_limiter.record_failure(source, now)
            raise
        verify_limiter.succeed(source, now)
        return {"ok": True, "auth_required": bool(settings.admin_token)}

    def channel_statuses() -> list[ChannelStatus]:
        registered = {status.channel: status for status in context.channels.statuses()}
        legacy = []
        # Older consoles expect QQ and Telegram rows even when disabled.
        for channel, enabled in (
            (ChannelType.QQ, settings.onebot_enabled),
            (ChannelType.TELEGRAM, settings.telegram_enabled),
        ):
            status = registered.pop(channel, None)
            if status is None:
                status = ChannelStatus(
                    channel=channel,
                    enabled=enabled,
                    detail=t('status.adapter_unavailable') if enabled else t('status.disabled'),
                )
            legacy.append(status)
        return [*legacy, *registered.values()]

    def media_status() -> dict[str, Any]:
        tts = context.tts
        return {
            "stt_configured": context.stt is not None and context.stt.is_configured(),
            "stt_model": settings.stt_model,
            "tts_provider": settings.tts_provider,
            "tts_configured": tts is not None and tts.is_configured(),
            "tts_model": tts.effective_model() if tts is not None else settings.tts_model,
            "tts_voice": settings.tts_voice,
            "tts_default_mode": settings.tts_default_mode,
            "ffmpeg_available": shutil.which("ffmpeg") is not None,
        }

    @api.get("/status")
    async def status(context: AppContext = Depends(selected)) -> dict[str, Any]:
        gateway = await context.muse.get_status()
        pending: int | None = 0
        monitor = getattr(context.watcher, "approvals", None)
        if gateway.authenticated:
            if monitor is not None:
                pending = monitor.count
            else:
                try:
                    pending = len(await context.muse.list_pending_approvals())
                except MuseError:
                    pending = None
        return {
            "version": __version__,
            "mock_mode": settings.muse_connect_mock,
            "gateway": gateway,
            "channels": channel_statuses(),
            "media": media_status(),
            "push_targets": push_manager.config.channels,
            "proxy_configured": proxy_manager.is_configured,
            "proxy": proxy_manager.summary().model_dump(mode="json"),
            "pending_approvals_count": pending,
            **(
                {"yolo_mode": monitor.yolo(), "approval_read_failures": monitor.failures}
                if monitor is not None
                else {}
            ),
            "active_bindings_count": len(await context.store.list_bindings()),
        }

    @api.get("/settings")
    async def get_settings() -> dict[str, Any]:
        return settings_manager.to_view()

    async def settings_saved(
        view: dict[str, Any], changed: list[str], *, title: str
    ) -> dict[str, Any]:
        await context.store.record_activity(
            kind="system",
            title=title,
            channel="web",
            metadata={"yolo_mode": settings.muse_yolo_mode} if "muse" in changed else {},
        )
        return {
            "ok": True,
            "reloaded_sections": changed,
            "settings": view,
            "channel_statuses": [
                item.model_dump(mode="json") for item in context.channels.statuses()
            ],
        }

    @api.put("/settings")
    async def update_settings(request: Request) -> dict[str, Any]:
        body = await _read_settings_payload(request)
        try:
            view, changed = await settings_manager.update(context.store, body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return await settings_saved(view, changed, title=t('m0549'))

    @api.post("/settings/reset")
    async def reset_settings(request: Request) -> dict[str, Any]:
        body = await _read_settings_payload(request, optional=True)
        section = body.get("section")
        if body.keys() - {"section"} or (section is not None and not isinstance(section, str)):
            raise HTTPException(400, t('m0999'))
        try:
            view, changed = await settings_manager.reset_to_env(context.store, section=section)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return await settings_saved(view, changed, title=t('m0532'))

    @api.post("/settings/tts/test")
    async def test_tts(request: Request) -> dict[str, Any]:
        started = monotonic()
        tts = TTSClient(settings.model_copy(), proxy_manager=proxy_manager)
        audio: dict[str, Any] = {"audio_url": None}
        error = None
        auth_failed = False
        status_code = None
        raw = await request.body()
        _require_json_content_type(request, raw)
        try:
            body = _TTSTestRequest.model_validate_json(raw) if raw.strip() else _TTSTestRequest()
            if body.voice is not None:
                try:
                    candidate = settings_manager.voice_candidate(body.voice)
                except ValueError as exc:
                    raise TTSConfigError(str(exc), provider=tts.provider_name()) from None
                tts = TTSClient(candidate, proxy_manager=proxy_manager)
            path = await tts.synthesize(body.text, settings.media_dir, fmt="mp3", strict=True)
            if path.suffix.lower() != ".mp3":
                path.unlink(missing_ok=True)
                raise TTSError(
                    t('m0895'),
                    provider=tts.provider_name(),
                )
            size = path.stat().st_size
            if not size:
                path.unlink(missing_ok=True)
                raise TTSError(t('m0917'), provider=tts.provider_name())
            audio = {
                "audio_url": f"/api/media/{quote(path.name, safe='')}",
                "mime_type": "audio/mpeg",
                "size_bytes": size,
            }
        except ValidationError:
            # Pydantic includes submitted field values in its error strings.
            error = t('m1000')
        except TTSError as exc:
            error, auth_failed, status_code = str(exc), exc.auth_failed, exc.status_code
        except (ProxyRequiredError, ProxyValidationError) as exc:
            error = str(exc)
        except ValueError:
            error = t('m0992')
        except Exception:
            error = t('m0916')

        provider = tts.provider_name()
        duration_ms = round((monotonic() - started) * 1000)
        if error is not None:
            await context.store.record_activity(
                level="error" if auth_failed else "warn",
                kind="media",
                title=t('m0182') if auth_failed else t('m0915'),
                detail=error,
                channel="web",
                metadata={"provider": provider, "status_code": status_code},
            )
        return {
            "ok": error is None,
            "provider": provider,
            "model": tts.effective_model(),
            "voice": tts.effective_voice(),
            "duration_ms": duration_ms,
            "error": error,
            "auth_failed": auth_failed,
            **audio,
        }

    @api.get("/system/about")
    async def system_about() -> dict[str, Any]:
        return update_checker.build_about_info(
            started_at=context.started_at, channels=context.channels
        ).model_dump(mode="json")

    def require_acp() -> None:
        if not settings.acp_enabled:
            raise HTTPException(400, t('m0027'))

    async def refresh_acp_threads() -> None:
        if bridge_registry is not None:
            for thread in await asyncio.to_thread(bridge_registry.list):
                context.acp_threads.setdefault(thread.session_id, thread)
                acp_owned.add(thread.session_id)
        # External side chats have a pinned account but no upstream deletion rights.
        for sid in accounts.acp_owners:
            context.acp_threads.setdefault(sid, AcpRemoteThread(session_id=sid))

    async def remove_acp_thread(session_id: str) -> bool:
        if session_id not in context.acp_threads or session_id in acp_busy:
            return False
        acp_busy.add(session_id)
        try:
            if session_id in acp_owned:
                try:
                    async with accounts.use(accounts.acp_owners.get(session_id, PRIMARY)) as owner:
                        await delete_muse_thread(owner.muse, session_id)
                except (MuseError, ProxyRequiredError, ProxyValidationError) as exc:
                    _LOG.warning("ACP bridge upstream cleanup failed (%s)", type(exc).__name__)
                if bridge_registry is not None:
                    await asyncio.to_thread(bridge_registry.discard, session_id)
                acp_owned.discard(session_id)
            context.acp_threads.pop(session_id, None)
            await accounts.remember_thread(session_id, None)
            return True
        finally:
            acp_busy.discard(session_id)

    @api.get("/acp/status")
    async def acp_status() -> dict[str, Any]:
        await refresh_acp_threads()
        async with accounts.use(accounts.routing.current.service) as active:
            gateway = await active.muse.get_status()
        status = AcpBridgeStatus(
            enabled=settings.acp_enabled,
            default_mode=settings.acp_default_mode,
            approval_mode=settings.acp_approval_mode,
            allow_outside_cwd=settings.acp_allow_outside_cwd,
            persist_sessions=settings.acp_persist_sessions,
            warm_pool_size=settings.acp_warm_pool_size,
            compact_threshold_chars=settings.acp_compact_threshold_chars,
            gateway_authenticated=gateway.authenticated,
            mock_mode=settings.muse_connect_mock,
            active_remote_threads=sorted(
                context.acp_threads.values(), key=lambda thread: thread.last_used_at, reverse=True
            ),
        )
        view = status.model_dump(mode="json")
        for thread in view["active_remote_threads"]:
            thread["account_id"] = accounts.acp_owners.get(thread["session_id"], PRIMARY)
        return {
            **view,
            "local_cli_command": "muse-connect acp",
            "remote_bridge_endpoint": "/api/acp",
        }

    @api.post("/acp/sessions")
    async def create_acp_session(body: _CreateChatRequest) -> dict[str, Any]:
        require_acp()
        title = body.title.strip() or "ACP Session"
        try:
            key = accounts.routing.current.service
            async with accounts.acp_account(key) as active:
                thread = await create_muse_thread(active.muse, title)
                await accounts.remember_thread(thread.session_id, key)
        except (MuseError, ProxyRequiredError, ProxyValidationError) as exc:
            raise _acp_gateway_error(exc) from None
        if bridge_registry is not None:
            await asyncio.to_thread(bridge_registry.put, thread)
        context.acp_threads[thread.session_id] = thread
        acp_owned.add(thread.session_id)
        return {"session": thread.model_dump(mode="json")}

    @api.post("/acp/sessions/{session_id}/prompt")
    async def prompt_acp_session(session_id: str, body: _AcpPromptRequest) -> dict[str, Any]:
        require_acp()
        # Remote callers may only supply inline base64 or Muse sandbox refs, never host paths.
        safe_attachments = [
            att.model_copy(update={"local_path": None}) for att in body.attachments
        ]
        if not body.text.strip() and not safe_attachments:
            raise HTTPException(400, t('m1021'))
        if session_id not in context.acp_threads:
            await refresh_acp_threads()
        if session_id in acp_busy:
            raise HTTPException(409, t('m0897'))
        acp_busy.add(session_id)
        try:
            key = accounts.acp_owners.get(
                session_id,
                PRIMARY if session_id in context.acp_threads else accounts.routing.current.service,
            )
            async with accounts.acp_account(key) as active:
                reply = await send_muse_prompt(
                    active.muse,
                    session_id,
                    body.text,
                    mode=body.mode,
                    attachments=safe_attachments or None,
                )
                if session_id not in accounts.acp_owners:
                    await accounts.remember_thread(session_id, key)
            # An administrator can prompt an existing side chat. Track that use
            # without granting ACP ownership or permission to delete the chat.
            thread = context.acp_threads.get(session_id) or AcpRemoteThread(session_id=session_id)
            thread.turn_count += 1
            thread.last_used_at = utc_now()
            context.acp_threads[session_id] = thread
            if bridge_registry is not None and session_id in acp_owned:
                await asyncio.to_thread(bridge_registry.put, thread)
        except (MuseError, ProxyRequiredError, ProxyValidationError) as exc:
            raise _acp_gateway_error(exc) from None
        finally:
            acp_busy.discard(session_id)
        return {"reply": reply.model_dump(mode="json", exclude={"interjected"})}

    @api.delete("/acp/sessions/{session_id}")
    async def delete_acp_session(session_id: str) -> dict[str, Any]:
        await refresh_acp_threads()
        if session_id in acp_busy:
            raise HTTPException(409, t('m0897'))
        await remove_acp_thread(session_id)
        return {"ok": True, "session_id": session_id}

    @api.post("/acp/cleanup")
    async def cleanup_acp_sessions(body: _AcpCleanupRequest | None = None) -> dict[str, Any]:
        await refresh_acp_threads()
        cutoff = utc_now() - THREAD_IDLE_AGE
        candidates = [
            thread.session_id
            for thread in context.acp_threads.values()
            if (body is not None and body.all) or thread.last_used_at <= cutoff
        ]
        removed = 0
        for session_id in candidates:
            thread = context.acp_threads.get(session_id)
            if thread is not None and ((body is not None and body.all) or thread.last_used_at <= cutoff):
                removed += await remove_acp_thread(session_id)
        return {"ok": True, "removed": removed}

    @api.post("/channels/telegram/sync-commands")
    async def sync_telegram_commands() -> dict[str, Any]:
        adapter = context.channels.get(ChannelType.TELEGRAM)
        status = adapter.status() if adapter is not None else None
        if adapter is None or status is None or not (status.enabled and status.connected):
            raise HTTPException(400, t('m0188'))
        return await adapter.sync_commands()

    @api.get("/info/overview")
    async def info_overview(context: AppContext = Depends(selected)) -> dict[str, Any]:
        gateway = await context.muse.get_status()
        muse = MuseOverviewInfo()
        if gateway.authenticated:
            try:
                muse = await context.muse.get_overview_info()
            except MuseError:
                pass
            # The request may have filled in the identity or detected an expired cookie.
            gateway = await context.muse.get_status()
        bindings = await context.store.list_bindings()
        return {
            "version": __version__,
            "mock_mode": settings.muse_connect_mock,
            "started_at": context.started_at.isoformat().replace("+00:00", "Z"),
            "uptime_sec": max(0, int((utc_now() - context.started_at).total_seconds())),
            "gateway": gateway,
            "muse": muse,
            "channels": channel_statuses(),
            "proxy": proxy_manager.summary().model_dump(mode="json"),
            "media": media_status(),
            "active_bindings_count": len(bindings),
            "bindings": bindings,
        }

    @api.get("/info/tasks")
    async def info_tasks(context: AppContext = Depends(selected)) -> dict[str, Any]:
        return {"tasks": await context.muse.list_tasks()}

    @api.get("/info/goals")
    async def info_goals(context: AppContext = Depends(selected)) -> dict[str, Any]:
        return {"goals": await context.muse.list_goals()}

    @api.get("/info/mail")
    async def info_mail(
        limit: int = Query(10, ge=1, le=50),
        context: AppContext = Depends(selected),
    ) -> MuseMailInfo:
        return await context.muse.get_mail_info(limit=limit)

    @api.get("/info/connectors")
    async def info_connectors(
        connected_only: bool = Query(True),
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        return {"connectors": await context.muse.list_connectors(connected_only=connected_only)}

    @api.get("/info/activity")
    async def info_activity(
        limit: int = Query(15, ge=1, le=50),
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        return {"activities": await context.muse.list_cloud_activity(limit=limit)}

    @api.get("/info/files")
    async def info_files(
        session_id: str | None = None,
        limit: int = Query(20, ge=1, le=100),
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        session_id = session_id or None
        return {
            "session_id": session_id,
            "files": await context.muse.list_session_files(session_id=session_id, limit=limit),
        }

    @api.post("/info/files/upload")
    async def upload_info_files(
        request: Request,
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type != "multipart/form-data":
            raise HTTPException(415, t('m0933'))
        async with request.form() as form:
            files = form.getlist("files")
            if not files or any(not isinstance(file, UploadFile) for file in files):
                raise HTTPException(400, t('m1037'))
            saved = await run_in_threadpool(
                save_uploads_checked,
                files,
                context.settings.media_dir,
                max_file_bytes=context.settings.upload_max_file_bytes,
                max_files=context.settings.upload_max_files,
            )
        media_dir = context.settings.media_dir.resolve()
        uploaded = []
        for item in saved:
            if not item.local_path:
                continue
            path = Path(item.local_path)
            info = await context.muse.upload_file(
                path, item.filename, mime_type=item.mime_type
            )
            if info.url is None and path.resolve().parent == media_dir:
                info = info.model_copy(
                    update={"url": "/api/media/" + quote(path.name, safe="")}
                )
            uploaded.append(info)
        await context.store.record_activity(
            level="success",
            kind="media",
            title=t('m0505'),
            detail=", ".join(file.filename for file in uploaded[:5]),
            channel="web",
            metadata={"count": len(uploaded)},
        )
        return {"files": [file.model_dump(mode="json") for file in uploaded]}

    @api.get("/info/search")
    async def info_search(
        q: str = Query(""),
        session_id: str | None = None,
        limit: int = Query(15, ge=1, le=50),
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        query = q.strip()
        if not query:
            raise HTTPException(400, t('m1016'))
        session_id = session_id or None
        return {
            "query": query,
            "session_id": session_id,
            "hits": await context.muse.search_messages(query, session_id=session_id, limit=limit),
        }

    @api.get("/proxy")
    async def get_proxy() -> dict[str, Any]:
        return proxy_manager.to_view().model_dump(mode="json")

    @api.put("/proxy")
    async def update_proxy(request: Request) -> dict[str, Any]:
        payload = await _read_proxy_update(request)
        assert payload is not None
        try:
            view = await proxy_manager.update(context.store, payload)
        except ProxyValidationError as exc:
            raise HTTPException(400, str(exc)) from None
        details = [
            t('m0387', arg0=view.default_proxy_masked or t('m0715')),
            t('m0342', arg0=t('m0571') if view.proxy_only else t('m0389')),
            *(
                f"{scope}: {rule.url_masked}"
                for scope, rule in view.services.items()
                if rule.mode == "custom"
            ),
        ]
        await context.store.record_activity(
            kind="network",
            title=t('m0550'),
            detail=", ".join(details),
            channel="web",
        )
        return {"ok": True, "proxy": view.model_dump(mode="json")}

    @api.post("/proxy/reset")
    async def reset_proxy() -> dict[str, Any]:
        view = await proxy_manager.reset_to_env(context.store)
        await context.store.record_activity(
            kind="network", title=t('m0531'), channel="web"
        )
        return {"ok": True, "proxy": view.model_dump(mode="json")}

    @api.post("/proxy/test")
    async def test_proxy(request: Request) -> dict[str, Any]:
        candidate = await _read_proxy_update(request, optional=True)
        try:
            result = await proxy_manager.test_connectivity(candidate)
        except ProxyValidationError as exc:
            raise HTTPException(400, str(exc)) from None
        return result.model_dump(mode="json")

    def wake_watcher() -> None:
        if wake := getattr(context.watcher, "wake", None):
            wake()

    async def push_config_response() -> dict[str, Any]:
        watchers = [ctx.watcher for ctx in accounts.im_contexts()]
        bindings = await accounts.im_bindings()
        last_poll_at = max(
            (ts for w in watchers if (ts := getattr(w, "last_poll_at", None))), default=None
        )
        errors = [w.last_error for w in watchers if getattr(w, "last_error", None)]
        if len(watchers) < len(accounts.routing.current.im_accounts()):
            errors.append(t('m1117'))
        targets = push_manager.resolve_targets(context.channels, known_bindings=bindings)
        return {
            "config": push_manager.config.model_dump(mode="json"),
            "channels": push_manager.channel_diagnostics(context.channels, known_bindings=bindings),
            "resolved_targets": targets,
            "watcher": {
                "poll_interval_sec": getattr(
                    watchers[0], "poll_interval", settings.muse_watch_interval_sec
                )
                if watchers
                else settings.muse_watch_interval_sec,
                "last_poll_at": (
                    last_poll_at.isoformat().replace("+00:00", "Z") if last_poll_at else None
                ),
                "last_error": "; ".join(dict.fromkeys(errors)) or None,
                "watched_sessions": sum(getattr(w, "watched_sessions_count", 0) for w in watchers),
                "forwarded_count": sum(getattr(w, "forwarded_count", 0) for w in watchers),
            },
            "persisted": push_manager.persisted,
        }

    @api.get("/push/config")
    async def get_push_config() -> dict[str, Any]:
        return await push_config_response()

    @api.put("/push/config")
    async def update_push_config(patch: dict[str, Any]) -> dict[str, Any]:
        try:
            config = await push_manager.update(context.store, patch)
        except ValidationError as exc:
            field = ".".join(map(str, exc.errors(include_input=False)[0]["loc"]))
            raise HTTPException(400, t('m0990', arg0=field)) from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        for active in accounts.im_contexts():
            if wake := getattr(active.watcher, "wake", None):
                wake()
        await context.store.record_activity(
            kind="push",
            title=t('m0548'),
            detail=t('m0628', arg0=t('m0523') if config.enabled else t('m0510'), arg1=len(config.routes)),
            channel="web",
        )
        return await push_config_response()

    @api.post("/push/send")
    async def send_push(body: _PushSendRequest) -> dict[str, Any]:
        try:
            return await context.router.send_proactive_manual(
                body.text,
                channels=body.channels,
                route_ids=body.route_ids,
                include_prefix=body.include_prefix,
                target=body.target,
                known_bindings=await accounts.im_bindings(),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @api.post("/push/poll-now")
    async def poll_push_now() -> dict[str, Any]:
        watchers = [ctx.watcher for ctx in accounts.im_contexts()]
        if len(watchers) != len(accounts.routing.current.im_accounts()):
            raise HTTPException(503, t('m1117'))
        if not all(hasattr(w, "poll_now") for w in watchers):
            raise HTTPException(503, t('m0578'))
        results = await asyncio.gather(*(w.poll_now() for w in watchers))
        return {
            "ok": all(r["ok"] for r in results),
            "forwarded": sum(r["forwarded"] for r in results),
            "watched_sessions": sum(r["watched_sessions"] for r in results),
            "last_poll_at": max(
                (r["last_poll_at"] for r in results if r["last_poll_at"]), default=None
            ),
            "error": "; ".join(dict.fromkeys(r["error"] for r in results if r["error"])) or None,
        }

    @api.post("/cookie")
    async def update_cookie(request: Request) -> dict[str, Any]:
        try:
            body = _CookieRequest.model_validate(await _read_settings_payload(request))
        except ValidationError:
            raise HTTPException(422, t('m0971')) from None
        if not body.cookie.strip():
            raise HTTPException(400, t('m1015'))
        try:
            gateway = await accounts.update_service(body.cookie, body.expected_vm)
        except ValueError as exc:
            raise HTTPException(400, t('m0039')) from exc
        except MuseAuthError:
            raise
        except MuseError as exc:
            if isinstance(exc.__cause__, ProxyRequiredError):
                raise HTTPException(400, str(exc.__cause__)) from None
            raise HTTPException(400, t('m0098')) from exc
        if not gateway.authenticated:
            raise MuseAuthError("Muse Cookie validation failed")
        wake_watcher()
        await context.store.record_activity(
            level="success", kind="auth", title=t('m0095'), channel="web"
        )
        return {"ok": True, "gateway": gateway}

    @api.get("/chats")
    async def chats(
        include_archived: bool = False,
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        read_all = getattr(context.muse, "list_console_sessions", None)
        return {
            "sessions": await read_all() if include_archived and read_all else await context.muse.list_sessions(),
            "bindings": await context.store.list_bindings(),
        }

    @api.post("/chats")
    async def create_chat(
        body: _CreateChatRequest,
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        session = await context.muse.create_session(body.title)
        await context.store.record_activity(
            kind="session", title=t('m0545'), channel="web", session_id=session.session_id
        )
        return {"session": session}

    @api.post("/chats/action")
    async def chat_action(
        request: Request,
        body: _ChatActionRequest,
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        read_all = getattr(context.muse, "list_console_sessions", None)
        update = getattr(context.muse, "update_session", None)
        if not read_all or not update:
            raise HTTPException(501, t('m0592'))
        sid, action, title = body.session_id.strip(), body.action, body.title.strip()
        if not sid:
            raise HTTPException(400, t('m1028'))
        if action == "rename" and not title:
            raise HTTPException(400, t('m0962'))
        current = next((s for s in await read_all() if s.session_id == sid and not s.is_main), None)
        if current is None:
            raise HTTPException(404, t('m0618'))
        if current.archived != (action == "unarchive"):
            raise HTTPException(409, t('m0903'))
        if action == "archive":
            await refresh_acp_threads()
            if any(b.muse_session_id == sid for b in await context.store.list_bindings()):
                raise HTTPException(409, t('m0900'))
            key = account_id(request)
            async with accounts.engine(key) as engine:
                if (
                    sid in app.state.context.acp_threads
                    and accounts.acp_owners.get(sid, PRIMARY) == key
                ) or any(row["session_id"] == sid for row in await engine.sessions.visible()):
                    raise HTTPException(409, t('m0902'))
                if context.router.session_busy(sid):
                    raise HTTPException(409, t('m0137'))

        await update(sid, action, title)
        # Read the upstream state instead of assuming that the write took effect.
        sessions = await read_all()
        saved = next((s for s in sessions if s.session_id == sid), None)
        if not saved or not {
            "rename": saved.title == title,
            "pin": saved.pinned,
            "unpin": not saved.pinned,
            "archive": saved.archived,
            "unarchive": not saved.archived,
        }[action]:
            raise HTTPException(502, t('m0675'))
        if action in {"rename", "archive", "unarchive"}:
            await context.router.sync_console_session(saved)
        label = {
            "rename": t('m0486'),
            "pin": t('m0485'),
            "unpin": t('m0482'),
            "archive": t('m0483'),
            "unarchive": t('m0484'),
        }[action]
        await context.store.record_activity(
            kind="session", title=label, channel="web", session_id=sid
        )
        return {"sessions": sessions}

    @api.get("/chats/messages")
    async def messages(
        session_id: str | None = None,
        limit: int = Query(40, ge=1, le=200),
        before_seq: int | None = Query(None, ge=1),
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        session_id = session_id or None
        if before_seq is None:
            history = await context.muse.get_history(session_id=session_id, limit=limit)
        else:
            read_before = getattr(context.muse, "get_history_before", None)
            if read_before is None:
                raise HTTPException(501, t('m0593'))
            history = await read_before(session_id, limit, before_seq=before_seq)
        media_dir = context.settings.media_dir.resolve()
        return {
            "session_id": session_id,
            "messages": [_message_json(message, media_dir) for message in history],
        }

    @api.post("/chat/send")
    async def send_chat(
        request: Request,
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        body, attachments = await _read_send(request, context)
        reply = await context.router.send_from_web(
            body.text,
            session_id=body.session_id or None,
            attachments=attachments or None,
            interject=settings.muse_interject_enabled,
        )
        return {
            "reply": _reply_json(reply, context.settings.media_dir.resolve()),
            "interjected": reply.interjected,
        }

    @api.get("/approvals")
    async def approvals(context: AppContext = Depends(selected)) -> dict[str, Any]:
        read = getattr(context.watcher, "read_approvals", context.muse.list_pending_approvals)
        try:
            return {"approvals": await read()}
        except ApprovalReadError as exc:
            delay = context.watcher.approvals.retry_in
            raise HTTPException(
                504 if exc.timeout else 503,
                t('m0310', arg0=exc),
                headers={"Retry-After": str(delay)},
            ) from None

    @api.post("/approvals/{approval_id}/decide")
    async def decide_approval(
        approval_id: str,
        body: _DecisionRequest,
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        if not body.decision.strip():
            raise HTTPException(400, t('m1029'))
        approval = await context.router.decide_approval(
            approval_id, body.decision, channel=ChannelType.WEB
        )
        return {"approval": approval}

    @api.get("/approvals/recent-test")
    async def approvals_recent_test(context: AppContext = Depends(selected)) -> dict[str, Any]:
        results = await diagnose_recent_approvals(context.muse, context.settings)
        return {
            "results": results,
            "rules": {
                "yolo_mode": context.settings.muse_yolo_mode,
                "trusted_sites": context.settings.muse_auto_approve_trusted_sites,
                "trusted_actions": context.settings.muse_auto_approve_trusted_actions,
                "trusted_chats": context.settings.muse_auto_approve_trusted_chats,
            },
        }

    @api.get("/stats/summary")
    async def stats_summary(
        days: int = Query(default=7, ge=1, le=30),
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        return await build_7day_stats(
            context.store,
            range_days=days,
            trusted_sites=context.settings.muse_auto_approve_trusted_sites,
        )

    @api.get("/contents")
    async def get_contents(context: AppContext = Depends(selected)) -> dict[str, Any]:
        return {"items": await load_content_stock(context.store)}

    @api.put("/contents")
    async def put_contents(request: Request, context: AppContext = Depends(selected)) -> dict[str, Any]:
        payload = await request.json()
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise HTTPException(400, "items harus berupa array")
        saved = await save_content_stock(context.store, items)
        return {"items": saved}

    @api.post("/backup/export-encrypted")
    async def backup_export_encrypted(
        request: Request,
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        payload = await request.json()
        password = str(payload.get("password") or "") if isinstance(payload, dict) else ""
        data = {
            "version": 1,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "muse_rules": {
                "watch_interval_sec": context.settings.muse_watch_interval_sec,
                "yolo_mode": context.settings.muse_yolo_mode,
                "auto_approve_trusted_sites": context.settings.muse_auto_approve_trusted_sites,
                "auto_approve_trusted_actions": context.settings.muse_auto_approve_trusted_actions,
                "auto_approve_trusted_chats": context.settings.muse_auto_approve_trusted_chats,
            },
            "contents": await load_content_stock(context.store),
        }
        try:
            return {"bundle": encrypt_backup_payload(data, password)}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @api.post("/backup/import-encrypted")
    async def backup_import_encrypted(
        request: Request,
        context: AppContext = Depends(selected),
    ) -> dict[str, Any]:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise HTTPException(400, "Payload tidak valid")
        password = str(payload.get("password") or "")
        bundle = payload.get("bundle")
        if not isinstance(bundle, dict):
            raise HTTPException(400, "Bundle backup tidak valid")
        try:
            restored = decrypt_backup_payload(bundle, password)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        restored_contents = 0
        if isinstance(restored.get("contents"), list):
            saved = await save_content_stock(context.store, restored["contents"])
            restored_contents = len(saved)
        restored_rules = False
        muse_rules = restored.get("muse_rules")
        if isinstance(muse_rules, dict) and settings_manager is not None:
            patch = {
                k: muse_rules[k]
                for k in (
                    "watch_interval_sec",
                    "yolo_mode",
                    "auto_approve_trusted_sites",
                    "auto_approve_trusted_actions",
                    "auto_approve_trusted_chats",
                )
                if k in muse_rules
            }
            if patch:
                await settings_manager.update(context.store, {"muse": patch})
                restored_rules = True
        return {
            "ok": True,
            "restored_contents": restored_contents,
            "restored_rules": restored_rules,
        }

    @api.get("/activities")
    async def activities(
        request: Request,
        limit: int = Query(100, ge=1),
        page: int | None = Query(default=None, ge=1),
        page_size: int = Query(default=30, ge=1, le=200),
        kind: str | None = Query(default=None),
        level: str | None = Query(default=None),
        channel: str | None = Query(default=None),
        q: str | None = Query(default=None),
        since_hours: int | None = Query(default=None, ge=1, le=24 * 365),
    ) -> dict[str, Any]:
        has_filters = any(
            (
                kind and kind != "all",
                level and level != "all",
                channel and channel != "all",
                q and q.strip(),
                since_hours is not None,
            )
        )
        key = account_id(request)
        if page is None and not has_filters:
            rows, _ = await accounts.history(key, min(limit, MAX_EVENTS))
            return {"activities": rows}
        since_iso = (
            (utc_now() - timedelta(hours=since_hours)).isoformat()
            if since_hours is not None
            else None
        )
        req_page = page or 1
        offset = (req_page - 1) * page_size
        rows, total, errors, warnings, _ = await accounts.history_page(
            key,
            limit=page_size,
            offset=offset,
            kind=kind,
            level=level,
            channel=channel,
            query=q,
            since_iso=since_iso,
        )
        total_pages = max(1, (total + page_size - 1) // page_size)
        if req_page > total_pages and total > 0:
            req_page = total_pages
            offset = (req_page - 1) * page_size
            rows, total, errors, warnings, _ = await accounts.history_page(
                key,
                limit=page_size,
                offset=offset,
                kind=kind,
                level=level,
                channel=channel,
                query=q,
                since_iso=since_iso,
            )
        return {
            "activities": rows,
            "total": total,
            "page": req_page,
            "page_size": page_size,
            "total_pages": total_pages,
            "has_more": req_page < total_pages,
            "errors": errors,
            "warnings": warnings,
        }

    async def export_logs(
        request: Request,
        ids: list[int] | None = None,
        *,
        kind: str | None = None,
        level: str | None = None,
        channel: str | None = None,
        q: str | None = None,
        since_hours: int | None = None,
    ) -> Response:
        key = account_id(request)
        has_filters = any(
            (
                kind and kind != "all",
                level and level != "all",
                channel and channel != "all",
                q and q.strip(),
                since_hours is not None,
            )
        )
        if has_filters and ids is None:
            since_iso = (
                (utc_now() - timedelta(hours=since_hours)).isoformat()
                if since_hours is not None
                else None
            )
            rows, _, _, _, active = await accounts.history_page(
                key,
                limit=MAX_EVENTS,
                offset=0,
                kind=kind,
                level=level,
                channel=channel,
                query=q,
                since_iso=since_iso,
            )
            rows.reverse()
        else:
            rows, active = await accounts.history(key, MAX_EVENTS)
        report = await support_report(
            rows,
            ids,
            active,
            service=key == accounts.routing.current.service,
            mock=settings.muse_connect_mock,
        )
        filename = report["exported_at"].strftime("muse2gate-%Y%m%d-%H%M%SZ.json")
        return Response(
            json.dumps(jsonable_encoder(report), ensure_ascii=False, indent=2),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @api.get("/activities/export")
    async def export_history(
        request: Request,
        kind: str | None = Query(default=None),
        level: str | None = Query(default=None),
        channel: str | None = Query(default=None),
        q: str | None = Query(default=None),
        since_hours: int | None = Query(default=None, ge=1, le=24 * 365),
    ) -> Response:
        return await export_logs(
            request, kind=kind, level=level, channel=channel, q=q, since_hours=since_hours
        )

    @api.post("/activities/export")
    async def export_selection(request: Request, body: _LogSelection) -> Response:
        return await export_logs(request, body.ids)

    @app.get("/api/events", dependencies=[Depends(require_stream_admin)])
    async def events(
        request: Request, context: AppContext = Depends(selected)
    ) -> StreamingResponse:
        return StreamingResponse(
            _activity_stream(
                context.store, request.scope.get("muse2gate_language", settings.language)
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.get("/api/media/{filename}", dependencies=[Depends(require_stream_admin)])
    async def media(
        filename: str,
        context: AppContext = Depends(selected),
    ) -> FileResponse:
        path = _path_inside(context.settings.media_dir.resolve(), filename)
        if not path.is_file():
            raise HTTPException(404, t('m0643'))
        mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        inline = (
            mime_type.startswith(("image/", "audio/", "video/")) and mime_type != "image/svg+xml"
        )
        return FileResponse(
            path,
            media_type=mime_type,
            filename=path.name,
            content_disposition_type="inline" if inline else "attachment",
            headers={
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
            },
        )

    @api.post("/mock/trigger")
    async def mock_trigger(
        body: _MockRequest,
        context: AppContext = Depends(selected),
    ) -> dict[str, bool]:
        if not settings.muse_connect_mock:
            raise HTTPException(404, t('m0753'))
        muse = cast("MockMuseGateway", context.muse)
        if body.kind == "proactive":
            muse.enqueue_proactive_message(body.text)
        else:
            muse.enqueue_approval(body.title, body.text)
        await context.watcher.poll_once()
        return {"ok": True}

    async def dispatch_webhook(
        request: Request,
        channel: ChannelType,
        unavailable: str,
        *,
        pass_query: bool = False,
    ) -> Response:
        adapter = context.channels.get(channel)
        handle_webhook = getattr(adapter, "handle_webhook", None)
        if handle_webhook is None:
            raise HTTPException(404, unavailable)
        raw_body = await _read_limited_body(request, _WEBHOOK_MAX_BYTES)
        if pass_query:
            status_code, payload = await handle_webhook(
                raw_body, dict(request.headers), dict(request.query_params)
            )
        else:
            status_code, payload = await handle_webhook(raw_body, dict(request.headers))
        if isinstance(payload, str):
            return PlainTextResponse(content=payload, status_code=status_code)
        return JSONResponse(content=payload, status_code=status_code)

    async def dispatch_webhook_verify(
        request: Request, channel: ChannelType, unavailable: str
    ) -> PlainTextResponse:
        adapter = context.channels.get(channel)
        verify = getattr(adapter, "handle_webhook_verify", None)
        if verify is None:
            raise HTTPException(404, unavailable)
        status_code, payload = await verify(dict(request.query_params))
        return PlainTextResponse(content=payload, status_code=status_code)

    async def _run_group_recall(
        channel: ChannelType,
        unavailable: str,
        group_id: str,
        message_id: str,
    ) -> dict[str, Any]:
        adapter = context.channels.get(channel)
        if adapter is None or not adapter.status().enabled:
            raise HTTPException(503, unavailable)
        result = await adapter.recall_message(group_id, message_id, scope=ChatScope.GROUP)
        await context.store.record_activity(
            level="success" if result.get("ok") else "error",
            kind="moderation",
            title=t('m0543') if result.get("ok") else t('m0637'),
            detail=f"{group_id} / {message_id}: {result.get('detail', '')}",
            channel=channel.value,
            metadata={
                "action": "recall",
                "group_id": group_id,
                "message_id": message_id,
                "operator": "web_admin",
                **{
                    k: result[k]
                    for k in ("code", "err_code", "http_status", "trace_id")
                    if result.get(k) not in (None, "")
                },
            },
        )
        return result

    async def _run_group_remove_members(
        channel: ChannelType,
        unavailable: str,
        admins: set[str],
        group_id: str,
        raw_members: list[str],
        *,
        empty_hint: str,
        reject_add_request: bool = False,
    ) -> dict[str, Any]:
        adapter = context.channels.get(channel)
        if adapter is None or not adapter.status().enabled:
            raise HTTPException(503, unavailable)
        cleaned = list(dict.fromkeys(m.strip() for m in raw_members if m.strip()))
        if not cleaned:
            raise HTTPException(400, empty_hint)
        if any(member in admins for member in cleaned):
            raise HTTPException(400, t('m0332'))
        if channel == ChannelType.QQ:
            result = await adapter.remove_group_members(
                group_id, cleaned, reject_add_request=reject_add_request
            )
        else:
            result = await adapter.remove_group_members(group_id, cleaned)
        await context.store.record_activity(
            level="success" if result.get("ok") else "error",
            kind="moderation",
            title=t('m0555') if result.get("ok") else t('m0840'),
            detail=t('m0279', arg0=group_id, arg1=len(cleaned), arg2=result.get('detail', '')),
            channel=channel.value,
            metadata={
                "action": "kick",
                "group_id": group_id,
                "member_ids": cleaned,
                "removed": result.get("removed", []),
                "failed": result.get("failed", []),
                "operator": "web_admin",
                **{
                    k: result[k]
                    for k in ("code", "err_code", "http_status", "trace_id")
                    if result.get(k) not in (None, "")
                },
            },
        )
        return result

    @api.post("/channels/qq-bot/groups/{group_openid}/recall")
    async def qq_bot_recall_group_message(
        group_openid: str, body: _QQBotRecallRequest
    ) -> dict[str, Any]:
        return await _run_group_recall(
            ChannelType.QQ_BOT, t('m0474'), group_openid, body.message_id
        )

    @api.post("/channels/qq-bot/groups/{group_openid}/remove-members")
    async def qq_bot_remove_group_members(
        group_openid: str, body: _QQBotRemoveMembersRequest
    ) -> dict[str, Any]:
        return await _run_group_remove_members(
            ChannelType.QQ_BOT,
            t('m0474'),
            context.settings.qq_bot_admins,
            group_openid,
            body.member_openids,
            empty_hint=t('m0980'),
        )

    @api.post("/channels/qq/groups/{group_id}/recall")
    async def qq_recall_group_message(
        group_id: str, body: _QQBotRecallRequest
    ) -> dict[str, Any]:
        return await _run_group_recall(
            ChannelType.QQ, t('m0166'), group_id, body.message_id
        )

    @api.post("/channels/qq/groups/{group_id}/remove-members")
    async def qq_remove_group_members(
        group_id: str, body: _QQRemoveMembersRequest
    ) -> dict[str, Any]:
        return await _run_group_remove_members(
            ChannelType.QQ,
            t('m0166'),
            context.settings.qq_admins,
            group_id,
            body.member_ids,
            empty_hint=t('m0981'),
            reject_add_request=body.reject_add_request,
        )

    @app.post("/webhooks/qq-bot")
    async def qq_bot_webhook(request: Request) -> Response:
        return await dispatch_webhook(request, ChannelType.QQ_BOT, t('m0474'))

    @app.post("/webhooks/feishu")
    async def feishu_webhook(request: Request) -> Response:
        return await dispatch_webhook(request, ChannelType.FEISHU, t('m1175'))

    @app.get("/webhooks/wecom")
    async def wecom_webhook_verify(request: Request) -> PlainTextResponse:
        return await dispatch_webhook_verify(request, ChannelType.WECOM, t('m0371'))

    @app.post("/webhooks/wecom")
    async def wecom_webhook(request: Request) -> Response:
        return await dispatch_webhook(
            request, ChannelType.WECOM, t('m0371'), pass_query=True
        )

    @app.get("/webhooks/whatsapp")
    async def whatsapp_webhook_verify(request: Request) -> PlainTextResponse:
        return await dispatch_webhook_verify(request, ChannelType.WHATSAPP, t('m0206'))

    @app.post("/webhooks/whatsapp")
    async def whatsapp_webhook(request: Request) -> Response:
        return await dispatch_webhook(
            request, ChannelType.WHATSAPP, t('m0206'), pass_query=True
        )

    @app.post("/webhooks/line")
    async def line_webhook(request: Request) -> Response:
        return await dispatch_webhook(
            request, ChannelType.LINE, t('m0082'), pass_query=True
        )

    @app.websocket("/onebot/v11/ws")
    async def reverse_ws(websocket: WebSocket) -> None:
        onebot = context.channels.get(ChannelType.QQ)
        handle_reverse_ws = getattr(onebot, "handle_reverse_ws", None)
        if handle_reverse_ws is None:
            handle_reverse_ws = getattr(context.onebot_adapter, "handle_reverse_ws", None)
        if handle_reverse_ws is None:
            await websocket.close(code=1008)
            return
        await handle_reverse_ws(websocket)

    api.include_router(compat_routes.admin_router(compat, accounts.admin_engine))
    app.include_router(api)
    app.include_router(
        create_update_router(update_manager, update_checker, require_admin, require_stream_admin)
    )
    app.include_router(
        create_group_chat_router(group_chat, accounts, settings, require_admin, require_stream_admin)
    )
    app.include_router(
        compat_routes.public_router(
            compat,
            context.started_at,
            accounts.api_engine,
            stt=context.stt,
            tts=context.tts,
        )
    )

    def static_headers(asset_path: str) -> dict[str, str]:
        headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "SAMEORIGIN",
            "Referrer-Policy": "same-origin",
        }
        if asset_path.startswith("assets/"):
            headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            headers["Cache-Control"] = "no-cache"
        return headers

    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    async def spa(path: str) -> FileResponse | HTMLResponse | JSONResponse:
        prefix, _, rest = path.partition("/")
        if prefix == "v1":
            return compat_routes.missing_route(rest)
        if prefix in {"api", "onebot", "webhooks"}:
            raise HTTPException(404, t('m0624'))
        candidate = _path_inside(static_dir, path)
        if candidate.is_file():
            return FileResponse(candidate, headers=static_headers(path))
        index = _path_inside(static_dir, "index.html")
        if index.is_file():
            if path.startswith("assets/"):
                raise HTTPException(404, t('m0643'))
            return FileResponse(index, headers=static_headers("index.html"))
        return HTMLResponse(
            t('m0025')
        )

    return app
