"""muse2gate runtime assembly and command line."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from sqlite3 import Error as SQLiteError
from typing import TYPE_CHECKING, cast
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI

from muse_connect import __version__
from muse_connect.channels.base import ChannelAdapter, ChannelRegistry
from muse_connect.config import Settings
from muse_connect.core.auto_approve import auto_approve_enabled
from muse_connect.core.diagnostics import failure_fields
from muse_connect.core.push import PushConfigManager
from muse_connect.core.router import MessageRouter
from muse_connect.core.settings_manager import RuntimeSettingsManager
from muse_connect.core.updater import OnlineUpdateManager, UpdateChecker
from muse_connect.i18n import normalize_language, set_system_language, t
from muse_connect.models import (
    IM_CHANNELS,
    ChannelType,
    GatewayStatus,
    utc_now,
)
from muse_connect.muse.base import MuseAuthError, MuseClient, MuseError
from muse_connect.muse.watcher import WatcherGateway as _WatcherGateway
from muse_connect.proxy import (
    ProxyChangeCallback,
    ProxyConfig,
    ProxyManager,
    ProxyRequiredError,
    ProxyValidationError,
    mask_proxy_url,
    validate_proxy_url,
)
from muse_connect.store import StateStore
from muse_connect.web.app import AppContext, create_app

if TYPE_CHECKING:
    from muse_connect.channels.onebot_v11 import OneBotV11Adapter
    from muse_connect.muse.watcher import MuseWatcher

_LOG = logging.getLogger(__name__)


def _build_gateway(settings: Settings, *, proxy_manager: ProxyManager) -> MuseClient:
    if settings.muse_connect_mock:
        from muse_connect.muse.mock import MockMuseGateway

        return MockMuseGateway(settings)
    from muse_connect.muse.gateway import MuseGateway

    return MuseGateway(settings, proxy_manager=proxy_manager)


class ChannelLifecycleManager:
    """Own the live IM adapters and their proxy subscriptions."""

    def __init__(
        self,
        settings: Settings,
        channels: ChannelRegistry,
        router: MessageRouter,
        proxy_manager: ProxyManager,
        watcher: MuseWatcher | None = None,
        *,
        context: AppContext | None = None,
    ) -> None:
        self.settings = settings
        self.channels = channels
        self.router = router
        self.proxy_manager = proxy_manager
        self.watcher = watcher
        self._context = context
        self._lock = asyncio.Lock()
        self._proxy_listeners: dict[ChannelType, ProxyChangeCallback] = {}
        self._prepared: set[ChannelType] = set()
        self._managed: dict[ChannelType, ChannelAdapter] = {}

    def _is_enabled(self, channel_type: ChannelType) -> bool:
        return {
            ChannelType.QQ: self.settings.onebot_enabled,
            ChannelType.QQ_BOT: self.settings.qq_bot_enabled,
            ChannelType.TELEGRAM: self.settings.telegram_enabled,
            ChannelType.FEISHU: self.settings.feishu_enabled,
            ChannelType.DINGTALK: self.settings.dingtalk_enabled,
            ChannelType.DISCORD: self.settings.discord_enabled,
            ChannelType.WECOM: self.settings.wecom_enabled,
            ChannelType.SLACK: self.settings.slack_enabled,
            ChannelType.MATRIX: self.settings.matrix_enabled,
            ChannelType.WHATSAPP: self.settings.whatsapp_enabled,
            ChannelType.LINE: self.settings.line_enabled,
        }.get(channel_type, False)

    def _build_adapter(self, channel_type: ChannelType) -> ChannelAdapter:
        match channel_type:
            case ChannelType.QQ:
                from muse_connect.channels.onebot_v11 import OneBotV11Adapter

                return OneBotV11Adapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.QQ_BOT:
                from muse_connect.channels.qq_bot import QQBotAdapter

                return QQBotAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.TELEGRAM:
                from muse_connect.channels.telegram import TelegramAdapter

                return TelegramAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.FEISHU:
                from muse_connect.channels.feishu import FeishuAdapter

                return FeishuAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.DINGTALK:
                from muse_connect.channels.dingtalk import DingTalkAdapter

                return DingTalkAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.DISCORD:
                from muse_connect.channels.discord import DiscordAdapter

                return DiscordAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.WECOM:
                from muse_connect.channels.wecom import WeComAdapter

                return WeComAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.SLACK:
                from muse_connect.channels.slack import SlackAdapter

                return SlackAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.MATRIX:
                from muse_connect.channels.matrix import MatrixAdapter

                return MatrixAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.WHATSAPP:
                from muse_connect.channels.whatsapp import WhatsAppAdapter

                return WhatsAppAdapter(self.settings, proxy_manager=self.proxy_manager)
            case ChannelType.LINE:
                from muse_connect.channels.line import LineAdapter

                return LineAdapter(self.settings, proxy_manager=self.proxy_manager)
        raise ValueError(f"Unsupported IM channel: {channel_type}")

    def _register_adapter(self, channel_type: ChannelType) -> ChannelAdapter:
        adapter = self._build_adapter(channel_type)
        adapter.set_inbound_handler(self.router.handle_inbound)
        if (handle_reaction := getattr(self.router, "handle_reaction", None)) is not None:
            adapter.set_reaction_handler(handle_reaction)
        self.channels.register(adapter)
        self._managed[channel_type] = adapter
        if channel_type == ChannelType.QQ and self._context is not None:
            self._context.onebot_adapter = cast("OneBotV11Adapter", adapter)
        return adapter

    def prepare_legacy_channels(self) -> None:
        # Preserve assembly-time access to the original channels. Boot creates
        # the live adapters after loading persisted settings and proxy policy.
        for channel_type in (ChannelType.QQ, ChannelType.TELEGRAM):
            if self._is_enabled(channel_type):
                self._register_adapter(channel_type)
                self._prepared.add(channel_type)

    def _unregister_adapter(self, channel_type: ChannelType) -> ChannelAdapter | None:
        callback = self._proxy_listeners.pop(channel_type, None)
        if callback is not None:
            self.proxy_manager.remove_change_listener(callback)
        self._prepared.discard(channel_type)
        self._managed.pop(channel_type, None)
        adapter = self.channels.unregister(channel_type)
        if channel_type == ChannelType.QQ and self._context is not None:
            self._context.onebot_adapter = None
        return adapter

    async def _stop_channel(self, channel_type: ChannelType) -> None:
        adapter = self._unregister_adapter(channel_type)
        if adapter is not None:
            await adapter.stop()

    async def sync_channel(self, channel_type: ChannelType, *, start_now: bool = True) -> None:
        async with self._lock:
            existing = self.channels.get(channel_type)
            if not self._is_enabled(channel_type):
                if existing is not None and self._managed.get(channel_type) is existing:
                    await self._stop_channel(channel_type)
                return
            await self._stop_channel(channel_type)

            adapter = self._register_adapter(channel_type)
            reload_proxy = getattr(adapter, "reload_proxy", None)
            if reload_proxy is not None and (
                channel_type != ChannelType.QQ or self.settings.onebot_mode == "forward"
            ):

                async def reload_active(config: ProxyConfig) -> None:
                    async with self._lock:
                        # A proxy update may already have taken a snapshot of its listeners.
                        if self._proxy_listeners.get(channel_type) is reload_active:
                            await reload_proxy(config)

                self._proxy_listeners[channel_type] = reload_active
                self.proxy_manager.add_change_listener(reload_active)

            if start_now:
                try:
                    await adapter.start()
                except (Exception, asyncio.CancelledError) as exc:
                    await self._stop_channel(channel_type)
                    if self._context is not None and not isinstance(exc, asyncio.CancelledError):
                        await self._context.store.record_activity(
                            kind="channel",
                            level="error",
                            title=t('m0797'),
                            channel=channel_type.value,
                            metadata={"code": "CHANNEL_START_FAILED", **failure_fields(exc)},
                        )
                    raise

    async def sync_all(self, *, start_now: bool = True) -> None:
        async with self._lock:
            for channel_type in tuple(self._prepared):
                self._unregister_adapter(channel_type)
        for channel_type in IM_CHANNELS:
            await self.sync_channel(channel_type, start_now=start_now)

    async def stop_all(self) -> None:
        async with self._lock, AsyncExitStack() as stack:
            for adapter in self.channels.all():
                if adapter.channel_type in IM_CHANNELS:
                    stack.push_async_callback(self._stop_channel, adapter.channel_type)

    async def on_settings_changed(self, changed_sections: set[str]) -> None:
        if "muse" in changed_sections and self.watcher is not None:
            self.watcher.poll_interval = max(0.2, self.settings.muse_watch_interval_sec)
            self.watcher.wake()
        for channel_type in IM_CHANNELS:
            if channel_type.value in changed_sections:
                try:
                    await self.sync_channel(channel_type, start_now=True)
                except Exception as exc:
                    _LOG.warning("Could not reload %s adapter (%s)", channel_type, type(exc).__name__)


def _iso_utc(timestamp: float) -> str:
    return (
        datetime.fromtimestamp(timestamp, UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


class _UtcTextFormatter(logging.Formatter):
    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return _iso_utc(record.created)


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, str] = {
            "timestamp": _iso_utc(record.created),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def apply_logging_settings(settings: Settings) -> None:
    level = settings.muse_connect_log_level.upper()
    formatter = (
        _JsonLogFormatter()
        if settings.muse_log_format == "json"
        else _UtcTextFormatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        logging.basicConfig(level=level, handlers=[handler])
    else:
        root.setLevel(level)
        for handler in root.handlers:
            if isinstance(handler.formatter, (_UtcTextFormatter, _JsonLogFormatter)):
                handler.setFormatter(formatter)


def _configure_logging(settings: Settings) -> None:
    apply_logging_settings(settings)
    # Request URLs can contain a Telegram Bot token or a browser media/SSE token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn_error = logging.getLogger("uvicorn.error")
    if not any(isinstance(item, _WebSocketLogFilter) for item in uvicorn_error.filters):
        uvicorn_error.addFilter(_WebSocketLogFilter())


class _WebSocketLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # WebSockets debug frames include single-use login grants and screen data.
        if record.levelno <= logging.DEBUG and record.msg in ("< %s", "> %s"):
            return False
        # Uvicorn logs WS handshakes through uvicorn.error, even with HTTP access logs off.
        if (
            '"WebSocket %s"' in str(record.msg)
            and isinstance(record.args, tuple)
            and len(record.args) >= 2
        ):
            address, path, *rest = record.args
            record.args = (address, str(path).partition("?")[0], *rest)
        return True


def build_runtime(settings: Settings) -> FastAPI:
    set_system_language(settings.language)
    from muse_connect.media.stt import STTClient
    from muse_connect.media.tts import TTSClient
    from muse_connect.muse.watcher import MuseWatcher

    started_at = utc_now()
    # Mock sessions and sequences start over on each run, so their bindings and
    # watcher cursor must start over with them and stay out of the live database.
    store = StateStore(Path(":memory:") if settings.muse_connect_mock else settings.db_path)
    proxy_manager = ProxyManager(settings)
    push_manager = PushConfigManager(settings)
    settings_manager = RuntimeSettingsManager(settings)
    update_checker = UpdateChecker(settings, proxy_manager)
    update_manager = OnlineUpdateManager(settings, proxy_manager, checker=update_checker)
    muse = _build_gateway(settings, proxy_manager=proxy_manager)
    stt = STTClient(settings, proxy_manager=proxy_manager)
    tts = TTSClient(settings, proxy_manager=proxy_manager)
    channels = ChannelRegistry()
    if (reload_muse := getattr(muse, "reload_proxy", None)) is not None:
        proxy_manager.add_change_listener(reload_muse)

    router = MessageRouter(
        settings,
        muse,
        store,
        channels,
        stt=stt,
        tts=tts,
        proxy_manager=proxy_manager,
        started_at=started_at,
        push_manager=push_manager,
        settings_manager=settings_manager,
    )
    watcher = MuseWatcher(
        cast(MuseClient, _WatcherGateway(router)),
        store,
        on_proactive_message=router.handle_proactive_message,
        on_approval=router.handle_approval_event,
        on_auth_error=router.handle_auth_error,
        poll_interval=settings.muse_watch_interval_sec,
        should_include_quoted=lambda: push_manager.config.forward_mode == "all_unhandled",
        should_watch_bound_sessions=lambda: push_manager.config.watch_bound_sessions,
        on_bound_session_message=router.handle_bound_session_message,
        followup_cursors=getattr(muse, "followup_cursors", None),
        on_followup=router.deliver_followup,
        is_push_enabled=lambda: push_manager.config.enabled,
        is_yolo_enabled=lambda: auto_approve_enabled(settings),
    )
    router.wake_watcher = getattr(watcher, "wake", None)
    router.approval_monitor = getattr(watcher, "approvals", None)
    context = AppContext(
        settings,
        store,
        muse,
        channels,
        router,
        watcher,
        stt,
        tts,
        proxy_manager=proxy_manager,
        started_at=started_at,
        push_manager=push_manager,
        settings_manager=settings_manager,
        update_checker=update_checker,
        update_manager=update_manager,
    )
    channel_manager = ChannelLifecycleManager(
        settings, channels, router, proxy_manager, watcher, context=context
    )
    channel_manager.prepare_legacy_channels()
    settings_listener_registered = False

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        nonlocal settings_listener_registered
        settings.ensure_dirs()
        async with AsyncExitStack() as stack:
            stack.push_async_callback(store.close)
            await store.initialize()
            await settings_manager.load_from_store(store)
            apply_logging_settings(settings)
            await proxy_manager.load_from_store(store)
            await push_manager.load_from_store(store)
            stack.push_async_callback(muse.close)
            await muse.connect()
            stack.push_async_callback(_app.state.accounts.close)
            await _app.state.accounts.initialize()
            stack.push_async_callback(channel_manager.stop_all)
            await channel_manager.sync_all(start_now=True)
            await _app.state.accounts.sync_watchers()
            if not settings_listener_registered:
                settings_manager.add_change_listener(channel_manager.on_settings_changed)
                settings_listener_registered = True
            stack.push_async_callback(watcher.stop)
            watcher.poll_interval = max(0.2, settings.muse_watch_interval_sec)
            await watcher.start()
            yield

    return create_app(context, lifespan)


async def _load_proxy_policy(settings: Settings) -> ProxyManager:
    proxy_manager = ProxyManager(settings)
    if not settings.muse_connect_mock and settings.db_path.is_file():
        store = StateStore(settings.db_path)
        try:
            await store.initialize(read_only=True)
            await proxy_manager.load_from_store(store)
        finally:
            await store.close()
    return proxy_manager


async def _check_gateway(settings: Settings, *, cookie: str | None = None) -> GatewayStatus:
    proxy_manager = await _load_proxy_policy(settings)
    muse = _build_gateway(settings, proxy_manager=proxy_manager)
    try:
        if cookie is not None:
            return await muse.update_cookie(cookie)
        return await muse.connect()
    finally:
        await muse.close()


def _url_configured(value: str | None, schemes: set[str]) -> bool:
    if not value:
        return False
    try:
        url = urlsplit(value)
        port = url.port
        return url.scheme in schemes and bool(url.hostname) and port != 0
    except ValueError:
        return False


def _doctor(settings: Settings) -> int:
    errors = 0

    def check(ok: bool, name: str, note: str, *, required: bool = True) -> None:
        nonlocal errors
        errors += int(not ok and required)
        print(f"{'OK' if ok else ('FAIL' if required else 'WARN'):4} {name}: {note}")

    check(sys.version_info >= (3, 11), "Python", sys.version.split()[0])
    try:
        check(True, "muse-cli", version("muse-cli"))
    except PackageNotFoundError:
        check(False, "muse-cli", t('m0966'))
    ffmpeg = shutil.which("ffmpeg")
    check(bool(ffmpeg), "ffmpeg", ffmpeg or t('m0570'), required=False)

    cookie_on_disk = settings.cookies_file.is_file() and settings.cookies_file.stat().st_size > 0
    check(
        cookie_on_disk,
        t('m0037'),
        str(settings.cookies_file) if cookie_on_disk else t('m0488'),
        required=False,
    )
    has_cookie = bool(settings.muse_cookie.strip()) or cookie_on_disk
    if settings.muse_connect_mock:
        check(True, t('m0148'), t('m0582'))
    else:
        check(
            has_cookie,
            t('m0148'),
            t('m0564')
            if has_cookie
            else t('m1024'),
        )

    def check_proxy_url(name: str, url: str, *, required: bool = False) -> None:
        try:
            valid = validate_proxy_url(url)
        except ProxyValidationError as exc:
            check(False, name, str(exc))
        else:
            check(bool(valid) or not required, name, mask_proxy_url(valid) or t('m0715'))

    try:
        proxy_manager = asyncio.run(_load_proxy_policy(settings))
    except (OSError, SQLiteError):
        check(False, t('m0351'), t('m1077'))
    else:
        view = proxy_manager.to_view()
        mode = t('m0340') if view.proxy_only else (t('m0522') if view.enabled else t('m0830'))
        source = t('m1101') if view.source == "runtime" else t('m0802')
        check(
            view.enabled or not view.proxy_only,
            t('m0351'),
            t('m0311', arg0=mode, arg1=t('m0437') if view.enabled else t('m0389'), arg2=source),
        )
        check_proxy_url(t('m0386'), proxy_manager.config.default_proxy)
        for scope, rule in proxy_manager.config.services.items():
            if rule.mode == "custom":
                check_proxy_url(t('m0287', arg0=scope), rule.url, required=True)
        active = {"muse", "tts"}
        if settings.telegram_enabled:
            active.add("telegram")
        stt_base = settings.stt_api_base_url.strip()
        if stt_base and (
            settings.stt_api_key.strip() or urlsplit(stt_base).hostname != "api.openai.com"
        ):
            active.add("stt")
        if settings.onebot_enabled:
            active.add("onebot_media")
        for scope, route in view.services.items():
            if view.proxy_only and route.effective_action == "blocked":
                check(False, t('m0282', arg0=scope), route.note, required=scope in active)
    if settings.onebot_enabled:
        mode_ok = settings.onebot_mode in {"reverse", "forward"}
        if settings.onebot_mode == "forward":
            mode_ok = _url_configured(settings.onebot_forward_ws_url, {"ws", "wss"})
        check(
            mode_ok,
            "QQ",
            settings.onebot_mode if mode_ok else t('m0986'),
        )
        check(
            bool(settings.qq_users or settings.qq_groups),
            t('m0170'),
            t('m0949')
            if not (settings.qq_users or settings.qq_groups)
            else t('m0563'),
            required=False,
        )
    else:
        check(True, "QQ", t('m0510'))

    def channel_enabled(enabled: bool, name: str, ok: bool, missing: str) -> None:
        if enabled:
            check(ok, name, t('m0563') if ok else missing)
        else:
            check(True, name, t('m0510'))

    channel_enabled(
        settings.qq_bot_enabled,
        t('m0473'),
        bool(
            settings.qq_bot_app_id.strip()
            and settings.qq_bot_client_secret.strip()
            and settings.qq_bot_mode in {"websocket", "webhook"}
        ),
        t('m1052'),
    )

    if settings.telegram_enabled:
        check(
            bool(settings.telegram_bot_token.strip()),
            "Telegram",
            t('m0565')
            if settings.telegram_bot_token.strip()
            else t('m1014'),
        )
        check(
            bool(settings.telegram_users or settings.telegram_groups),
            t('m0190'),
            t('m0950')
            if not (settings.telegram_users or settings.telegram_groups)
            else t('m0563'),
            required=False,
        )
    else:
        check(True, "Telegram", t('m0510'))

    channel_enabled(
        settings.feishu_enabled,
        t('m1174'),
        bool(settings.feishu_app_id.strip() and settings.feishu_app_secret.strip())
        and settings.feishu_mode in {"long_connection", "webhook"},
        t('m1047'),
    )
    channel_enabled(
        settings.dingtalk_enabled,
        t('m1119'),
        bool(settings.dingtalk_client_id.strip() and settings.dingtalk_client_secret.strip()),
        t('m1044'),
    )
    channel_enabled(
        settings.discord_enabled,
        "Discord",
        bool(settings.discord_bot_token.strip()),
        t('m1013'),
    )
    channel_enabled(
        settings.wecom_enabled,
        t('m0358'),
        all(
            value.strip()
            for value in (
                settings.wecom_corp_id,
                settings.wecom_agent_id,
                settings.wecom_secret,
                settings.wecom_token,
                settings.wecom_encoding_aes_key,
            )
        ),
        t('m1056'),
    )
    channel_enabled(
        settings.slack_enabled,
        "Slack",
        bool(settings.slack_bot_token.strip() and settings.slack_app_token.strip()),
        t('m1053'),
    )
    channel_enabled(
        settings.matrix_enabled,
        "Matrix",
        _url_configured(settings.matrix_homeserver, {"http", "https"})
        and bool(settings.matrix_access_token.strip()),
        t('m0985'),
    )
    channel_enabled(
        settings.whatsapp_enabled,
        "WhatsApp",
        all(
            value.strip()
            for value in (
                settings.whatsapp_phone_number_id,
                settings.whatsapp_access_token,
                settings.whatsapp_verify_token,
                settings.whatsapp_app_secret,
            )
        ),
        t('m1057'),
    )
    channel_enabled(
        settings.line_enabled,
        "LINE",
        bool(
            settings.line_channel_access_token.strip()
            and settings.line_channel_secret.strip()
        ),
        t('m1050'),
    )
    return int(errors > 0)


def _reexec_current_process() -> None:
    args = [sys.executable, "-m", "muse_connect", *sys.argv[1:]]
    _LOG.info(t('m0768'))
    sys.stdout.flush()
    sys.stderr.flush()
    if os.name == "posix":
        os.execv(sys.executable, args)
    subprocess.Popen(args, close_fds=True)


def cli() -> int:
    # Resolve the interface language before building the parser so --help
    # itself is localized: --lang flag, then env, then Indonesian default.
    argv = sys.argv[1:]
    flag_language = None
    for index, arg in enumerate(argv):
        if arg in ("--lang", "--language") and index + 1 < len(argv):
            flag_language = argv[index + 1]
        elif arg.startswith(("--lang=", "--language=")):
            flag_language = arg.split("=", 1)[1]
    set_system_language(
        normalize_language(flag_language)
        or normalize_language(os.environ.get("MUSE2GATE_LANGUAGE"))
        or normalize_language(os.environ.get("MUSE_CONNECT_LANGUAGE"))
        or "id"
    )
    # prog follows the invoked alias (muse2gate or legacy muse-connect).
    parser = argparse.ArgumentParser(description=t("cli.description"))
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--lang",
        "--language",
        choices=("id", "en"),
        default=None,
        help=t("cli.language_help"),
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    run = subcommands.add_parser("run", help=t('m0436'))
    run.add_argument("--mock", action="store_true", help=t('m0381'))
    run.add_argument("--host", help=t('m0886'))
    run.add_argument("--port", type=int, help=t('m0887'))
    login = subcommands.add_parser("login", help=t('m0741'))
    login.add_argument("cookie", nargs="?", help=t('m0833'))
    subcommands.add_parser("status", help=t('m0745'))
    subcommands.add_parser("doctor", help=t('m0749'))
    acp_stdio = subcommands.add_parser("acp", help=t('m1115'))
    acp_stdio.add_argument("--token", help=t('m0885'))
    codeg = subcommands.add_parser("print-codeg-config", help=t('m0803'))
    zed = subcommands.add_parser("print-zed-config", help=t('m0804'))
    for command in (acp_stdio, codeg, zed):
        command.add_argument("--mock", action="store_true", help=t('m0380'))
        command.add_argument("--remote", metavar="URL", help=t('m1110'))
        command.add_argument("--mode", choices=("local_coding", "cloud_muse"))
        command.add_argument("--approval", choices=("ask", "read_only", "auto"))
    cleanup = subcommands.add_parser("acp-cleanup", help=t('m0796'))
    cleanup.add_argument("--dry-run", action="store_true", help=t('m0426'))
    cleanup.add_argument("--all", action="store_true", help=t('m0415'))
    args = parser.parse_args()
    settings = Settings()
    if args.lang:
        settings = settings.model_copy(update={"language": args.lang})
    set_system_language(settings.language)

    if args.command == "run":
        overrides = {}
        if args.mock:
            overrides["muse_connect_mock"] = True
        if args.host is not None:
            overrides["muse_connect_host"] = args.host
        if args.port is not None:
            overrides["muse_connect_port"] = args.port
        settings = settings.model_copy(update=overrides)
        log_level = settings.muse_connect_log_level.upper()
        _configure_logging(settings)
        app = build_runtime(settings)
        restart_requested = False

        def _request_restart() -> None:
            nonlocal restart_requested
            restart_requested = True
            sig = signal.SIGTERM if os.name == "posix" else signal.SIGINT
            signal.raise_signal(sig)

        update_manager = getattr(getattr(app, "state", None), "update_manager", None)
        if update_manager is not None:
            update_manager.set_restart_callback(_request_restart)

        uvicorn.run(
            app,
            host=settings.muse_connect_host,
            port=settings.muse_connect_port,
            log_level=log_level.lower(),
            log_config=None,
            access_log=False,
        )
        if restart_requested:
            _reexec_current_process()
        return 0
    if args.command == "doctor":
        return _doctor(settings)
    if args.command in {"acp", "print-codeg-config", "print-zed-config", "acp-cleanup"}:
        from muse_connect.acp.server import (
            build_codeg_config,
            build_zed_config,
            cleanup_acp_threads,
            run_acp_stdio,
        )

        try:
            if args.command == "acp":
                return asyncio.run(run_acp_stdio(
                    settings,
                    remote_url=args.remote if args.remote is not None else settings.acp_remote_url,
                    remote_token=args.token if args.token is not None else settings.acp_remote_token,
                    mock=args.mock, mode=args.mode, approval=args.approval,
                ))
            if args.command == "acp-cleanup":
                count = asyncio.run(cleanup_acp_threads(
                    settings, dry_run=args.dry_run, all_threads=args.all,
                ))
                label = t('m0844') if args.dry_run else t('m0553')
                print(f"{label}: {count}")
                return 0
            build_config = build_codeg_config if args.command == "print-codeg-config" else build_zed_config
            print(json.dumps(
                build_config(
                    remote_url=args.remote, mock=args.mock, mode=args.mode or settings.acp_default_mode,
                    approval=args.approval or settings.acp_approval_mode,
                ),
                ensure_ascii=True, indent=2,
            ))
            return 0
        except (ValueError, ProxyRequiredError, ProxyValidationError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        except (OSError, SQLiteError, MuseError):
            print(t('m0026'), file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            return 130
    try:
        if args.command == "login":
            cookie = (
                args.cookie
                if args.cookie is not None
                else getpass.getpass("Muse hatch_sess Cookie: ")
            )
            if not cookie.strip():
                raise MuseAuthError("Empty Cookie")
            real_settings = settings.model_copy(update={"muse_connect_mock": False})
            status = asyncio.run(_check_gateway(real_settings, cookie=cookie))
            if not status.authenticated:
                raise MuseAuthError("Cookie validation failed")
            print(t('m0096', arg0=settings.cookies_file))
            return 0
        status = asyncio.run(_check_gateway(settings))
        print(status.model_dump_json(indent=2))
        return int(not (status.connected and status.authenticated))
    except MuseAuthError:
        print(t('m0097'), file=sys.stderr)
        return 1
    except MuseError as exc:
        detail = (
            str(exc.__cause__)
            if isinstance(exc.__cause__, ProxyRequiredError)
            else t('m0144')
        )
        print(detail, file=sys.stderr)
        return 1
    except (OSError, SQLiteError):
        print(t('m1077'), file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        return 130


if __name__ == "__main__":
    raise SystemExit(cli())
