"""Isolated account workspaces shared by the console, channels and API transports."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request

from muse_connect.compat.engine import CompatEngine
from muse_connect.compat.schema import CompatError
from muse_connect.core.auto_approve import auto_approve_enabled
from muse_connect.core.router import MessageRouter
from muse_connect.i18n import t
from muse_connect.models import ActivityEvent, GatewayStatus, InboundMessage, ReactionEvent, utc_now
from muse_connect.muse.base import MuseAuthError, MuseClient, MuseError
from muse_connect.muse.gateway import MuseGateway, _cookie_header, parse_cookie_input
from muse_connect.muse.mock import MockMuseGateway
from muse_connect.muse.quota import QuotaAuthError, QuotaError, decode_quota, fetch_quota
from muse_connect.muse.watcher import MuseWatcher, WatcherGateway
from muse_connect.proxy import ProxyManager
from muse_connect.store import StateStore
from muse_connect.web.routing import PRIMARY as PRIMARY
from muse_connect.web.routing import Routing

if TYPE_CHECKING:
    from muse_connect.web.app import AppContext

_KEY = "console:muse_profiles:v1"


@dataclass
class _Workspace:
    context: AppContext
    engine: CompatEngine
    users: int = 0
    streams: int = 0
    proxy_manager: ProxyManager | None = None
    proxy_listener: Any = None

    async def close(self):
        if self.proxy_manager is not None and self.proxy_listener is not None:
            self.proxy_manager.remove_change_listener(self.proxy_listener)
            self.proxy_listener = None
        await self.context.watcher.stop()
        await self.engine.close()
        await self.context.muse.close()
        await self.context.store.close()


def account_id(request: Request) -> str:
    selected = request.headers.get("x-muse-account")
    query = request.query_params.get("account")
    if selected and query and selected != query:
        raise HTTPException(400, t('m1004'))
    return selected or query or PRIMARY


def _label(value: Any) -> str:
    if not isinstance(value, str) or len(value.strip()) > 40 or not value.isprintable():
        raise HTTPException(400, t('m0959'))
    return value.strip()


class AccountManager:
    def __init__(self, service: AppContext, proxy: ProxyManager, compat: CompatEngine):
        self.service = service
        self.proxy = proxy
        self.mock = service.settings.muse_connect_mock
        self._lock = asyncio.Lock()
        self._open: dict[str, _Workspace] = {}
        self._key: Fernet | None = None
        self._refreshing: set[str] = set()
        self.compat = compat
        self.routing = Routing(service.settings, service.store)
        self._expired: set[str] = set()
        self.acp_owners: dict[str, str] = {}
        self._failover_cursors: dict[str, int] = {}
        self._initialized = False
        self.group_account_in_use: Callable[[str], Awaitable[bool]] | None = None
        self.group_inbound: Callable[[InboundMessage], Awaitable[bool]] | None = None
        service.router.im_dispatch = self._dispatch_from_router
        service.router.owns_channel = lambda ch: self.routing.current.channel(ch) == PRIMARY

    async def close(self):
        for workspace in self._open.values():
            await workspace.close()
        self._open.clear()
        self._initialized = False

    async def initialize(self) -> None:
        if self._initialized:
            return
        await self.routing.load()
        self.acp_owners = json.loads(await self.service.store.get_kv("acp:accounts") or "{}")
        records = await self._records()
        await self.routing.prune(set(records))
        # The initial login can originate from cookies.txt or the environment.
        # Retain its identity across an expired handshake and subsequent renewal.
        status = await self.service.muse.get_status()
        if status.authenticated and status.vm_id and records[PRIMARY].get("vm_id") != status.vm_id:
            self._remember_primary(records, status)
            await self._write(records)
        # Restore only accounts with a background role. An unauthenticated route
        # stays pinned and retries on its own watcher, never on the primary VM.
        for key, record in records.items():
            if key == PRIMARY or not (record.get("yolo") or key in self.routing.current.targets()):
                continue
            try:
                login = self._cookie(record)
            except HTTPException:
                self._expired.add(key)
                continue
            gateway = MuseGateway(
                self._settings(key),
                proxy_manager=self.proxy,
                profile_cookie=login,
                expected_vm=record["vm_id"],
            )
            workspace = await self._workspace(key, gateway, yolo=record.get("yolo", False))
            self._open[key] = workspace
        self._initialized = True

    def _watch(self, key: str, workspace: _Workspace) -> bool:
        return bool(
            workspace.streams
            or auto_approve_enabled(workspace.context.settings)
            or key in self.routing.current.targets()
        )

    async def sync_watchers(self) -> None:
        async def sync(key: str, workspace: _Workspace) -> None:
            if self._watch(key, workspace):
                await workspace.context.watcher.start()
            else:
                await workspace.context.watcher.stop()

        await asyncio.gather(*(sync(key, ws) for key, ws in self._open.items()))

    async def settings_changed(self, sections: set[str]) -> None:
        async with self._lock:
            await self.routing.prune(set(await self._records()))
            for key, workspace in self._open.items():
                ctx = workspace.context
                updated = self._settings(key)
                updated.muse_yolo_mode = ctx.settings.muse_yolo_mode
                for name in type(updated).model_fields:
                    setattr(ctx.settings, name, getattr(updated, name))
                if "muse" in sections:
                    ctx.watcher.poll_interval = max(0.2, updated.muse_watch_interval_sec)
                    ctx.watcher.wake()
        await self.sync_watchers()

    async def update_routing(self, body: dict) -> dict:
        candidate = self.routing.change(body, set(await self._records()))
        before = self.routing.current
        if candidate == before:
            return self.routing.view()
        verify = {
            key
            for mapping, previous in (
                (candidate.channels, before.channels),
                (candidate.keys, before.keys),
            )
            for name, key in mapping.items()
            if previous.get(name) != key
        }
        if before.service != candidate.service:
            verify.add(candidate.service)
        for key in verify:
            await self.verify(key)
        async with self._lock:
            # Recheck membership and revision after the network calls.
            candidate = self.routing.change(body, set(await self._records()))
            await self.routing.save(candidate)
        await self.sync_watchers()
        await self.service.store.record_activity(
            kind="system", title=t('m1087'), channel="web"
        )
        return self.routing.view()

    async def set_web_yolo(self, key: str, enabled: bool) -> None:
        await self.set_yolo(key, enabled)
        if key == PRIMARY or key in self._open:
            async with self.use(key) as active:
                await active.store.record_activity(
                    kind="approval",
                    title=t('m0504', arg0=t('m0571') if enabled else t('m0389')),
                    channel="web",
                    metadata={"yolo_mode": enabled},
                )

    async def set_yolo(self, key: str, enabled: bool) -> None:
        if type(enabled) is not bool:
            raise HTTPException(400, t('m1032'))
        if key == PRIMARY:
            await self.service.settings_manager.update(
                self.service.store, {"muse": {"yolo_mode": enabled}}
            )
            return
        if enabled:
            await self.verify(key)
        async with self._lock:
            records = await self._records()
            self._require(records, key)["yolo"] = enabled
            await self._write(records)
            workspace = self._open.get(key)
            if workspace:
                workspace.context.settings.muse_yolo_mode = enabled
                workspace.context.watcher.wake()
        if workspace:
            watcher = workspace.context.watcher
            if self._watch(key, workspace):
                await watcher.start()
            else:
                await watcher.stop()

    async def _dispatch_from_router(self, event: InboundMessage | ReactionEvent) -> bool:
        # The service router already offered the message to its group hook.
        if self.service.router.group_inbound is not None:
            return await self._dispatch_account(event)
        return await self.dispatch(event)

    async def dispatch(self, event: InboundMessage | ReactionEvent) -> bool:
        if isinstance(event, InboundMessage) and self.group_inbound and await self.group_inbound(event):
            return True
        return await self._dispatch_account(event)

    async def _dispatch_account(self, event: InboundMessage | ReactionEvent) -> bool:
        key = self.routing.current.channel(event.channel)
        try:
            if key in self._expired and not (
                isinstance(event, InboundMessage) and event.text.strip().lower() == "/yolo off"
            ):
                raise MuseAuthError(t('m1067'))
            if key == PRIMARY:
                return False
            async with self.use(key) as ctx:
                if isinstance(event, ReactionEvent):
                    await ctx.router.handle_reaction(event)
                else:
                    await ctx.router.handle_inbound(event)
        except (MuseError, HTTPException):
            adapter = self.service.channels.get(event.channel)
            if adapter is not None and isinstance(event, InboundMessage):
                await self.service.router._say(
                    adapter, event, t('m0774')
                )
        return True

    @asynccontextmanager
    async def acp_account(self, key: str):
        async with self.use(key) as active:
            if key in self._expired or getattr(active.muse, "login_expired", False):
                raise MuseAuthError(t('m1067'))
            yield active

    @asynccontextmanager
    async def _lease(self, key: str, *, stream: bool = False):
        if key == PRIMARY:
            yield None
            return
        async with self._lock:
            workspace = await self._resolve(key)
            if stream:
                workspace.streams += 1
            else:
                workspace.users += 1
        try:
            if stream and workspace.streams == 1:
                await workspace.context.watcher.start()
            yield workspace
        finally:
            if stream:
                workspace.streams -= 1
                if not self._watch(key, workspace):
                    await workspace.context.watcher.stop()
            else:
                workspace.users -= 1

    @asynccontextmanager
    async def engine(self, key: str):
        if key == PRIMARY:
            yield self.compat
            return
        async with self._lease(key) as workspace:
            yield workspace.engine

    def engines(self) -> list[CompatEngine]:
        return [self.compat, *(workspace.engine for workspace in self._open.values())]

    @staticmethod
    def _quota_used(records: dict[str, dict], key: str) -> float | None:
        record = records.get(key)
        if not isinstance(record, dict):
            return None
        quota = record.get("quota")
        vm_id = record.get("vm_id")
        if not isinstance(quota, dict) or not vm_id or record.get("quota_vm") != vm_id:
            return None
        used = quota.get("used_percent")
        if isinstance(used, bool) or not isinstance(used, (int, float)):
            return None
        value = float(used)
        return value if math.isfinite(value) else None

    def _candidate_ready(
        self, key: str, records: dict[str, dict], threshold: float
    ) -> bool:
        if key in self._expired:
            return False
        if key == PRIMARY:
            if getattr(self.service.muse, "login_expired", False):
                return False
        elif workspace := self._open.get(key):
            if getattr(workspace.context.muse, "login_expired", False):
                return False
        used = self._quota_used(records, key)
        return used is None or used < threshold

    @staticmethod
    def _fallback_keys(
        preferred: str, records: dict[str, dict], policy
    ) -> list[str]:
        raw = policy.pool or list(records)
        base = [key for key in dict.fromkeys(raw) if key in records or key == preferred]
        return [key for key in base if key != preferred]

    def _failover_order(
        self,
        owner: str,
        preferred: str,
        records: dict[str, dict],
        policy,
    ) -> list[str]:
        fallback = self._fallback_keys(preferred, records, policy)
        if policy.strategy == "least_used":
            fallback = [
                key
                for _, key in sorted(
                    enumerate(fallback),
                    key=lambda item: (
                        self._quota_used(records, item[1]) is None,
                        self._quota_used(records, item[1]) or 0.0,
                        item[0],
                    ),
                )
            ]
        elif policy.strategy == "round_robin" and fallback:
            cursor = self._failover_cursors.get(owner, 0) % len(fallback)
            fallback = fallback[cursor:] + fallback[:cursor]
        return [preferred, *fallback]

    def _record_failover_selection(
        self,
        owner: str,
        preferred: str,
        records: dict[str, dict],
        policy,
        selected: str,
    ) -> None:
        if policy.strategy != "round_robin" or selected == preferred:
            return
        fallback = self._fallback_keys(preferred, records, policy)
        if selected in fallback:
            self._failover_cursors[owner] = (fallback.index(selected) + 1) % len(fallback)

    @asynccontextmanager
    async def api_engine(self, owner: str):
        preferred = self.routing.current.api(owner)
        policy = self.routing.current.failover
        if not policy.enabled:
            try:
                async with self.engine(preferred) as engine:
                    if preferred in self._expired or getattr(
                        engine.muse, "login_expired", False
                    ):
                        raise MuseAuthError(t('m1067'))
                    yield engine
            except (HTTPException, MuseError):
                raise CompatError(
                    t('m0034'), 503, "account_unavailable"
                ) from None
            return

        records = await self._records()
        for key in self._failover_order(owner, preferred, records, policy):
            if not self._candidate_ready(key, records, policy.quota_threshold_percent):
                continue
            lease = self.engine(key)
            try:
                engine = await lease.__aenter__()
            except (HTTPException, MuseError):
                continue
            try:
                if key in self._expired or getattr(engine.muse, "login_expired", False):
                    continue
                if key != preferred:
                    self._record_failover_selection(
                        owner, preferred, records, policy, key
                    )
                    await self.service.store.record_activity(
                        kind="system",
                        title=t('m0036'),
                        detail=t('m0035', arg0=preferred, arg1=key),
                        channel="web",
                        metadata={
                            "from": preferred,
                            "to": key,
                            "strategy": policy.strategy,
                        },
                    )
                try:
                    yield engine
                    return
                except (HTTPException, MuseError):
                    raise CompatError(
                        t('m0034'),
                        503,
                        "account_unavailable",
                    ) from None
            finally:
                await lease.__aexit__(None, None, None)

        raise CompatError(
            t('m0034'), 503, "account_unavailable"
        )

    @asynccontextmanager
    async def admin_engine(self, request: Request):
        async with self.engine(account_id(request)) as engine:
            yield engine

    async def remember_thread(self, sid: str, key: str | None) -> None:
        async with self._lock:
            if key is None:
                self.acp_owners.pop(sid, None)
            else:
                self.acp_owners[sid] = key
            # Standalone ACP embedders may supply a file registry without a running store.
            if self._initialized:
                await self.service.store.set_kv("acp:accounts", json.dumps(self.acp_owners))

    def im_contexts(self) -> list[AppContext]:
        return [
            self.service if key == PRIMARY else self._open[key].context
            for key in self.routing.current.im_accounts()
            if key == PRIMARY or key in self._open
        ]

    async def im_bindings(self) -> list:
        bindings = []
        for ctx in self.im_contexts():
            bindings.extend(
                b for b in await ctx.store.list_bindings() if ctx.router.owns_channel(b.channel)
            )
        return bindings

    def _cipher(self, *, create: bool = False) -> Fernet:
        if self._key:
            return self._key
        if self.mock:
            self._key = Fernet(Fernet.generate_key())
            return self._key
        path = self.service.settings.muse_config_dir / "profiles.key"
        try:
            if create and not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                with os.fdopen(
                    os.open(path, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600), "wb"
                ) as file:
                    file.write(Fernet.generate_key())
            self._key = Fernet(path.read_bytes())
            return self._key
        except (ValueError, OSError):
            raise HTTPException(503, t('m0666')) from None

    async def _records(self) -> dict[str, dict]:
        raw = await self.service.store.get_kv(_KEY)
        return json.loads(raw) if raw else {PRIMARY: {}}

    async def _write(self, records: dict[str, dict]):
        await self.service.store.set_kv(_KEY, json.dumps(records, ensure_ascii=False))

    @staticmethod
    def _require(records: dict[str, dict], key: str) -> dict:
        if key not in records or (key != PRIMARY and not re.fullmatch("[0-9a-f]{32}", key)):
            raise HTTPException(404, t('m1090'))
        return records[key]

    def _cookie(self, record: dict) -> str:
        try:
            return self._cipher().decrypt(record["credential"].encode()).decode()
        except (InvalidToken, KeyError, UnicodeError):
            raise HTTPException(409, t('m0662')) from None

    def _settings(self, key: str):
        base = self.service.settings
        directory = base.data_dir / ("mock-profiles" if self.mock else "profiles") / key
        return base.model_copy(
            update={
                "muse_connect_data_dir": directory,
                "muse_cookie": "",
                "muse_yolo_mode": False,
            }
        )

    async def _login(
        self, key: str, cookie: str, expected: str = ""
    ) -> tuple[MuseGateway | MockMuseGateway, GatewayStatus]:
        settings = self._settings(key)
        if self.mock:
            gateway = MockMuseGateway(settings, profile_id=key)
            return gateway, await gateway.update_cookie(cookie)
        gateway = MuseGateway(
            settings, proxy_manager=self.proxy, profile_cookie=cookie, expected_vm=expected
        )
        try:
            status = await gateway.verify_profile()
            if not status.vm_id:
                raise MuseAuthError(t('m0709'))
            return gateway, status
        except BaseException:
            await gateway.close()
            raise

    async def _workspace(
        self, key: str, gateway: MuseGateway | MockMuseGateway, *, yolo: bool = False
    ) -> _Workspace:
        settings = gateway.settings
        settings.muse_yolo_mode = yolo
        store = StateStore(Path(":memory:") if self.mock else settings.db_path)
        channels = self.service.channels
        push = self.service.router.push_manager
        router = MessageRouter(
            settings,
            gateway,
            store,
            channels,
            proxy_manager=self.proxy,
            push_manager=push,
            stt=self.service.stt,
            tts=self.service.tts,
            started_at=self.service.started_at,
        )
        router.config_store = self.service.store
        router.owns_channel = lambda ch: self.routing.current.channel(ch) == key
        router.save_yolo = lambda enabled: self.set_yolo(key, enabled)

        async def notify(message):
            if key in self.routing.current.targets() and any(
                router.owns_channel(adapter.channel_type) for adapter in channels.all()
            ):
                await router.handle_proactive_message(message)
                return
            await store.record_activity(
                kind="message", title=t('m0124'), session_id=message.session_id, channel="web"
            )

        watcher = MuseWatcher(
            cast(MuseClient, WatcherGateway(router)),
            store,
            on_proactive_message=notify,
            on_approval=router.handle_approval_event,
            on_auth_error=router.handle_auth_error,
            poll_interval=settings.muse_watch_interval_sec,
            should_include_quoted=lambda: push.config.forward_mode == "all_unhandled",
            should_watch_bound_sessions=lambda: push.config.watch_bound_sessions,
            on_bound_session_message=router.handle_bound_session_message,
            followup_cursors=lambda: getattr(router.muse, "followup_cursors", dict)(),
            on_followup=router.deliver_followup,
            is_push_enabled=lambda: (
                push.config.enabled or key not in self.routing.current.targets()
            ),
            is_yolo_enabled=lambda: auto_approve_enabled(settings),
        )
        router.approval_monitor = watcher.approvals
        router.wake_watcher = watcher.wake
        engine = CompatEngine(settings, store, gateway, router)
        engine.capacity = self.compat
        workspace = _Workspace(
            replace(
                self.service,
                settings=settings,
                store=store,
                channels=channels,
                router=router,
                muse=gateway,
                watcher=watcher,
                acp_threads={},
                onebot_adapter=None,
            ),
            engine,
        )

        async def reload_proxy(_config: Any = None) -> None:
            reload = getattr(workspace.context.muse, "reload_proxy", None)
            if reload is not None:
                await reload()

        workspace.proxy_manager = self.proxy
        workspace.proxy_listener = reload_proxy
        self.proxy.add_change_listener(reload_proxy)
        try:
            await store.initialize()
        except BaseException:
            await workspace.close()
            raise
        return workspace

    async def _resolve(self, key: str) -> _Workspace:
        if key not in self._open:
            record = self._require(await self._records(), key)
            try:
                gateway, _ = await self._login(key, self._cookie(record), record["vm_id"])
            except MuseAuthError:
                self._expired.add(key)
                raise
            self._expired.discard(key)
            self._open[key] = await self._workspace(key, gateway, yolo=record.get("yolo", False))
        return self._open[key]

    @asynccontextmanager
    async def use(self, key: str, *, stream: bool = False):
        if key == PRIMARY:
            yield self.service
            return
        async with self._lease(key, stream=stream) as workspace:
            yield workspace.context

    async def history(self, key: str, limit: int) -> tuple[list[ActivityEvent], AppContext | None]:
        # A saved profile's logs must remain available when the upstream login
        # is exactly what failed. Reading diagnostics never opens a Muse socket.
        if key == PRIMARY:
            return await self.service.store.list_activities(limit), self.service
        async with self._lock:
            self._require(await self._records(), key)
            if workspace := self._open.get(key):
                ctx = workspace.context
                return await ctx.store.list_activities(limit), ctx
            path = self._settings(key).db_path
            if self.mock or not path.is_file():
                return [], None
            store = StateStore(path)
            try:
                await store.initialize(read_only=True)
                return await store.list_activities(limit), None
            finally:
                await store.close()

    async def history_page(
        self,
        key: str,
        *,
        limit: int = 30,
        offset: int = 0,
        kind: str | None = None,
        level: str | None = None,
        channel: str | None = None,
        query: str | None = None,
        since_iso: str | None = None,
    ) -> tuple[list[ActivityEvent], int, int, int, AppContext | None]:
        kwargs = {
            "limit": limit,
            "offset": offset,
            "kind": kind,
            "level": level,
            "channel": channel,
            "query": query,
            "since_iso": since_iso,
        }
        if key == PRIMARY:
            rows, total, errors, warnings = await self.service.store.query_activities(**kwargs)
            return rows, total, errors, warnings, self.service
        async with self._lock:
            self._require(await self._records(), key)
            if workspace := self._open.get(key):
                ctx = workspace.context
                rows, total, errors, warnings = await ctx.store.query_activities(**kwargs)
                return rows, total, errors, warnings, ctx
            path = self._settings(key).db_path
            if self.mock or not path.is_file():
                return [], 0, 0, 0, None
            store = StateStore(path)
            try:
                await store.initialize(read_only=True)
                rows, total, errors, warnings = await store.query_activities(**kwargs)
                return rows, total, errors, warnings, None
            finally:
                await store.close()

    async def list(self) -> list[dict]:
        records = await self._records()
        result = []
        for key, record in records.items():
            workspace = self._open.get(key)
            client = (
                self.service.muse
                if key == PRIMARY
                else workspace.context.muse
                if workspace
                else None
            )
            status = await client.get_status() if client else None
            vm_id = status.vm_id if status and status.vm_id else record.get("vm_id", "")
            if status and not status.cookie_present:
                vm_id = ""
            quota_matches = bool(vm_id) and record.get("quota_vm") == vm_id
            expired = key in self._expired or getattr(client, "login_expired", False)
            result.append(
                {
                    "id": key,
                    "is_service": key == self.routing.current.service,
                    "yolo_mode": self.service.settings.muse_yolo_mode
                    if key == PRIMARY
                    else record.get("yolo", False),
                    "connected": status.connected if status else None,
                    "expired": expired,
                    "label": record.get("label", ""),
                    "identity": (status.identity if status else "") or record.get("identity", ""),
                    "vm_id": vm_id,
                    "authenticated": False if expired else status.authenticated if status else None,
                    "cookie_present": status.cookie_present if status else True,
                    "last_checked_at": status.last_checked_at
                    if status
                    else record.get("last_checked_at"),
                    "quota": record.get("quota") if quota_matches else None,
                    "quota_history": record.get("quota_history", []) if quota_matches else [],
                    "quota_error": record.get("quota_error", "") if quota_matches else "",
                }
            )
        return result

    async def preview_login(
        self, target: str | None, profile_id: str, cookie: str
    ) -> GatewayStatus:
        """Use a disposable connection. Never replace the running login during review."""
        gateway, status = await self._login("" if target == PRIMARY else profile_id, cookie)
        try:
            if not status.authenticated or not status.vm_id:
                raise MuseAuthError(t('m0709'))
            known = {item["id"]: item["vm_id"] for item in await self.list()}
            if target is not None:
                if target not in known:
                    raise HTTPException(404, t('m1090'))
                if known[target] and known[target] != status.vm_id:
                    raise HTTPException(409, t('m0822'))
            if any(key != target and vm == status.vm_id for key, vm in known.items()):
                raise HTTPException(409, t('m0907'))
            return status
        finally:
            await gateway.close()

    async def save(
        self,
        body: dict,
        key: str | None = None,
        *,
        new_id: str | None = None,
        verified_vm: str | None = None,
    ) -> str:
        raw = body.get("cookie")
        if not isinstance(raw, str) or not raw.strip():
            raise HTTPException(400, t('m1011'))
        label = _label(body.get("label", ""))
        cookie = raw.strip() if self.mock else _cookie_header(parse_cookie_input(raw))
        if key == PRIMARY:
            raise HTTPException(400, t('m0926'))
        if key:
            self._require(await self._records(), key)
        adding = key is None
        key = key or new_id or uuid4().hex
        # Validate remotely before taking the registry lock or touching the active workspace.
        gateway, status = await self._login(key, cookie)
        new = None
        async with self._lock:
            try:
                records = await self._records()
                if (adding and key in records) or (verified_vm and status.vm_id != verified_vm):
                    raise HTTPException(409, t('m0827'))
                record = {} if adding else self._require(records, key)
                self._check_idle(key)
                if record and status.vm_id != record["vm_id"]:
                    raise HTTPException(409, t('m0821'))
                default = await self.service.muse.get_status()
                service_vm = default.vm_id or (
                    records[PRIMARY].get("vm_id") if default.cookie_present else ""
                )
                if status.vm_id == service_vm or any(
                    other != key
                    and other != PRIMARY
                    and (
                        item["vm_id"] == status.vm_id or self.mock and self._cookie(item) == cookie
                    )
                    for other, item in records.items()
                ):
                    raise HTTPException(409, t('m0907'))
                cipher = self._cipher(create=len(records) == 1)
                records[key] = {
                    **record,
                    "label": label if "label" in body else record.get("label", ""),
                    "credential": cipher.encrypt(cookie.encode()).decode(),
                    "vm_id": status.vm_id,
                    "identity": status.identity,
                    "last_checked_at": utc_now().isoformat(),
                }
                old = self._open.get(key)
                if not old:
                    new = await self._workspace(key, gateway, yolo=record.get("yolo", False))
                await self._write(records)
            except BaseException:
                if new:
                    await new.close()
                else:
                    await gateway.close()
                raise
            if new:
                self._open[key] = new
            else:
                # Keep the same store, router and event streams on credential renewal.
                ctx = old.context
                if self.mock:
                    await gateway.close()
                    await ctx.muse.connect()
                else:
                    previous = ctx.muse
                    gateway.settings = ctx.settings
                    ctx.muse = ctx.router.muse = gateway
                    old.engine.muse = old.engine.sessions.muse = gateway
                    await previous.close()
                ctx.watcher.wake()
                await ctx.store.record_activity(kind="auth", title=t('m0142'), channel="web")
            self._expired.discard(key)
        if new and self._watch(key, new):
            await new.context.watcher.start()
        return key

    def _check_idle(self, key: str):
        workspace = self._open.get(key)
        if key in self._refreshing or (
            workspace and (workspace.users or workspace.engine.active_requests)
        ):
            raise HTTPException(409, t('m0908'))

    async def rename(self, key: str, label: str):
        async with self._lock:
            records = await self._records()
            self._require(records, key)["label"] = _label(label)
            await self._write(records)

    async def remove(self, key: str):
        if key == PRIMARY:
            raise HTTPException(409, t('m0406'))
        async with self._lock:
            records = await self._records()
            self._require(records, key)
            if self.group_account_in_use and await self.group_account_in_use(key):
                raise HTTPException(409, t('m0905'))
            self._check_idle(key)
            if key in self.routing.current.targets():
                raise HTTPException(409, t('m0941'))
            if key in self.acp_owners.values():
                raise HTTPException(409, t('m0940'))
            if key in self._open and self._open[key].streams:
                raise HTTPException(409, t('m0776'))
            del records[key]
            await self._write(records)
            await self.routing.prune(set(records))
            self._expired.discard(key)
            old = self._open.pop(key, None)
            if old:
                await old.close()

    async def verify(self, key: str):
        async with self.use(key) as ctx:
            status = await ctx.muse.get_status(refresh=True)
            if not status.authenticated and getattr(ctx.muse, "login_expired", False):
                raise MuseAuthError(t('m1067'))
            if not status.authenticated or status.last_error:
                raise HTTPException(502, t('m0674'))
            self._expired.discard(key)

    @staticmethod
    def _remember_primary(records: dict[str, dict], status: GatewayStatus) -> None:
        previous = records[PRIMARY]
        same = (previous.get("vm_id") or previous.get("quota_vm")) == status.vm_id
        records[PRIMARY] = {
            **(previous if same else {}),
            "label": previous.get("label", ""),
            "identity": status.identity,
            "vm_id": status.vm_id,
        }

    async def update_service(self, cookie: str, expected_vm: str | None) -> GatewayStatus:
        async with self._lock:
            records = await self._records()
            muse = self.service.muse
            if isinstance(muse, MuseGateway):
                current = await muse.get_status()

                def validate_vm(vm_id: str):
                    if any(
                        item["vm_id"] == vm_id for key, item in records.items() if key != PRIMARY
                    ):
                        raise HTTPException(409, t('m0907'))
                    # The account editor renews a specific login. Older /cookie clients
                    # can still replace a service login without a VM precondition.
                    if expected_vm is not None and any(
                        known and known != vm_id for known in (expected_vm, current.vm_id)
                    ):
                        raise HTTPException(409, t('m0333'))

                status = await muse.update_cookie(cookie, validate_vm=validate_vm)
            else:
                status = await muse.update_cookie(cookie)
            if status.authenticated:
                self._expired.discard(PRIMARY)
                self._remember_primary(records, status)
                await self._write(records)
            return status

    async def refresh(self, key: str):
        async with self._lock:
            records = await self._records()
            record = self._require(records, key)
            if key in self._refreshing:
                raise HTTPException(409, t('m0909'))
            service = self.service.muse
            if key != PRIMARY:
                vm, cookie = record["vm_id"], self._cookie(record)
            elif self.mock:
                vm, cookie = (await service.get_status()).vm_id, ""
            elif isinstance(service, MuseGateway) and (login := service.quota_login()):
                vm, cookie = login
            else:
                raise HTTPException(409, t('m0948'))
            self._refreshing.add(key)
        try:
            error = ""
            rejected = False
            try:
                if self.mock:
                    quota = decode_quota(
                        {
                            "usage_row_label": t('m0752'),
                            "usage": {
                                "percent_used": 34 if key == PRIMARY else 82,
                                "resets_at": (utc_now() + timedelta(days=3)).isoformat(),
                            },
                            "topup_balance": 10000 if key == PRIMARY else 0,
                        }
                    )
                else:
                    quota = await fetch_quota(cookie, self.proxy)
            except QuotaError as exc:
                quota, error = None, str(exc)
                rejected = isinstance(exc, QuotaAuthError)
                ctx = (
                    self.service
                    if key == PRIMARY
                    else (self._open[key].context if key in self._open else None)
                )
                if ctx and record.get("quota_error") != error:
                    await ctx.store.record_activity(
                        kind="system",
                        level="warn",
                        title=t('m1173'),
                        detail=error,
                        channel="web",
                        metadata={"code": "QUOTA_FAILED"},
                    )
            async with self._lock:
                records = await self._records()
                record = self._require(records, key)
                if (
                    key == PRIMARY
                    and isinstance(service, MuseGateway)
                    and service.quota_login() != (vm, cookie)
                ):
                    raise HTTPException(409, t('m1089'))
                if rejected:
                    self._expired.add(key)
                if record.get("quota_vm") != vm:
                    record.pop("quota", None)
                    record.pop("quota_history", None)
                if quota:
                    self._expired.discard(key)
                    samples = record.get("quota_history", [])
                    record["quota_history"] = (samples + [quota])[-96:]
                    record["quota"] = quota
                record.update(quota_vm=vm, quota_error=error)
                await self._write(records)
        finally:
            self._refreshing.discard(key)
