from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from muse_connect.core.auto_approve import diagnose_approval
from muse_connect.muse.gateway import _object, _parse_approval
from muse_connect.store import StateStore

CONTENT_STOCK_KEY = "console:content_stock:v1"


async def diagnose_recent_approvals(muse: Any, settings: Any, *, limit: int = 12) -> list[dict[str, Any]]:
    raw_entries: list[dict[str, Any]] = []
    rpc = getattr(muse, "_rpc", None)
    if callable(rpc):
        try:
            data = await rpc(
                "egress.approvals",
                lambda sdk_gw: _object(sdk_gw.call_json("egress.approvals", body={}, timeout=10.0)),
            )
            for key in ("pending_approvals", "recent_approvals", "pending", "recent"):
                rows = data.get(key)
                if isinstance(rows, list):
                    for item in rows:
                        if isinstance(item, dict):
                            raw_entries.append(item)
                    if raw_entries:
                        break
        except Exception:
            raw_entries = []

    seen: set[str] = set()
    now_ms = int(time.time() * 1000)
    results: list[dict[str, Any]] = []

    for orig in raw_entries:
        aid = str(orig.get("approval_id") or "").strip()
        if not aid or aid in seen:
            continue
        seen.add(aid)
        copy_raw = dict(orig)
        original_status = str(copy_raw.get("status") or "pending")
        copy_raw["status"] = "pending"
        parsed = _parse_approval(copy_raw, now_ms)
        if parsed is None:
            continue
        approval, _ = parsed
        diag = diagnose_approval(
            approval,
            yolo_mode=bool(getattr(settings, "muse_yolo_mode", False)),
            sites=str(getattr(settings, "muse_auto_approve_trusted_sites", "")),
            actions=str(getattr(settings, "muse_auto_approve_trusted_actions", "")),
            chats=str(getattr(settings, "muse_auto_approve_trusted_chats", "")),
        )
        diag["original_status"] = original_status
        diag["original_decision"] = orig.get("decision")
        results.append(diag)
        if len(results) >= limit:
            break

    if not results:
        for approval in await muse.list_pending_approvals():
            diag = diagnose_approval(
                approval,
                yolo_mode=bool(getattr(settings, "muse_yolo_mode", False)),
                sites=str(getattr(settings, "muse_auto_approve_trusted_sites", "")),
                actions=str(getattr(settings, "muse_auto_approve_trusted_actions", "")),
                chats=str(getattr(settings, "muse_auto_approve_trusted_chats", "")),
            )
            diag["original_status"] = getattr(approval, "status", "pending")
            diag["original_decision"] = None
            results.append(diag)
            if len(results) >= limit:
                break

    return results


from collections import Counter
import re

_KNOWN_PLATFORMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("facebook.com", re.compile(r"\bfacebook\b", re.IGNORECASE)),
    ("instagram.com", re.compile(r"\binstagram\b", re.IGNORECASE)),
    ("github.com", re.compile(r"\bgithub\b", re.IGNORECASE)),
    ("cloudflare.com", re.compile(r"\bcloudflare\b", re.IGNORECASE)),
    ("threads.net", re.compile(r"\bthreads\b", re.IGNORECASE)),
    ("x.com", re.compile(r"\btwitter\b|\bx\.com\b", re.IGNORECASE)),
    ("linkedin.com", re.compile(r"\blinkedin\b", re.IGNORECASE)),
)

_REASON_LABELS = {
    "trusted_site": "Situs terpercaya",
    "trusted_action": "Aksi terpercaya",
    "trusted_chat": "Chat terpercaya",
    "yolo": "Mode YOLO",
    "untrusted": "Ditahan manual (belum terpercaya)",
    "purchase": "Ditahan (pembelian / checkout)",
}


def _extract_hosts(meta: dict[str, Any], detail: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    hosts = meta.get("hosts")
    if isinstance(hosts, list):
        for h in hosts:
            host = str(h or "").strip().lower()
            if host:
                found.append((host, "metadata"))
    connector = str(meta.get("connector_method") or "").strip().lower()
    if connector and not found:
        found.append((connector.split(":")[0], "connector"))
    if not found and detail:
        for domain, pattern in _KNOWN_PLATFORMS:
            if pattern.search(detail):
                found.append((domain, "detail"))
    return found


def _parse_trusted_sites(raw: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[\s,;]+", raw or ""):
        cleaned = part.strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


async def _scalar_int(store: StateStore, sql: str, params: tuple[Any, ...] = ()) -> int:
    try:
        cursor = await store.conn.execute(sql, params)
        row = await cursor.fetchone()
        return int(row[0] or 0) if row is not None else 0
    except Exception:
        return 0


async def build_7day_stats(
    store: StateStore,
    *,
    range_days: int = 7,
    trusted_sites: str = "",
) -> dict[str, Any]:
    if range_days not in (1, 7, 14, 30):
        range_days = 7
    now = datetime.now(timezone.utc)
    granularity = "hour" if range_days == 1 else "day"

    if granularity == "hour":
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        bucket_keys = [
            (current_hour - timedelta(hours=offset)).isoformat().replace("+00:00", "Z")
            for offset in range(23, -1, -1)
        ]
        since_dt = current_hour - timedelta(hours=23)
        prev_since_dt = since_dt - timedelta(hours=24)
    else:
        bucket_keys = [
            (now - timedelta(days=offset)).date().isoformat()
            for offset in range(range_days - 1, -1, -1)
        ]
        since_dt = datetime.fromisoformat(f"{bucket_keys[0]}T00:00:00+00:00")
        prev_since_dt = since_dt - timedelta(days=range_days)

    buckets: dict[str, dict[str, Any]] = {
        key: {
            "date": key,
            "auto_approved": 0,
            "manual_held": 0,
            "purchase_held": 0,
            "failed": 0,
            "pushes": 0,
            "handled_events": 0,
            "total_events": 0,
        }
        for key in bucket_keys
    }

    heatmap_keys = [
        (now - timedelta(days=offset)).date().isoformat()
        for offset in range(29, -1, -1)
    ]
    heatmap_counts: dict[str, int] = {d: 0 for d in heatmap_keys}

    totals = {
        "auto_approved": 0,
        "manual_held": 0,
        "purchase_held": 0,
        "failed": 0,
        "pushes": 0,
        "total_events": 0,
        "handled_events": 0,
        "handled_events_all_time": 0,
        "all_time_events": 0,
        "conversations_bound": 0,
        "group_chats": 0,
        "group_messages": 0,
        "errors": 0,
        "warnings": 0,
    }
    prev_totals = {
        "auto_approved": 0,
        "manual_held": 0,
        "purchase_held": 0,
        "pushes": 0,
        "total_events": 0,
    }

    source_counts: Counter[str] = Counter()
    source_origins: dict[str, str] = {}
    reason_counts: Counter[str] = Counter()
    approve_durations: list[int] = []
    earliest_event_at: str | None = None
    latest_event_at: str | None = None
    has_prev_data = False

    since_iso = since_dt.isoformat()
    totals["all_time_events"] = await _scalar_int(store, "SELECT COUNT(*) FROM activity_events")
    totals["conversations_bound"] = await _scalar_int(store, "SELECT COUNT(*) FROM session_bindings")
    totals["group_chats"] = await _scalar_int(store, "SELECT COUNT(*) FROM group_chats")
    totals["group_messages"] = await _scalar_int(store, "SELECT COUNT(*) FROM group_messages")
    totals["handled_events_all_time"] = await _scalar_int(store, "SELECT COUNT(*) FROM handled_events")

    try:
        cursor = await store.conn.execute(
            "SELECT MIN(created_at), MAX(created_at) FROM activity_events"
        )
        row = await cursor.fetchone()
        if row is not None:
            earliest_event_at = str(row[0]) if row[0] else None
            latest_event_at = str(row[1]) if row[1] else None
    except Exception:
        pass

    try:
        if granularity == "hour":
            cursor = await store.conn.execute(
                "SELECT substr(created_at, 1, 13) AS h, COUNT(*) FROM handled_events WHERE created_at >= ? GROUP BY h",
                (since_iso,),
            )
            for row in await cursor.fetchall():
                hour_prefix = str(row[0] or "")
                key = f"{hour_prefix}:00:00Z" if len(hour_prefix) == 13 else ""
                count = int(row[1] or 0)
                if key in buckets:
                    buckets[key]["handled_events"] += count
                    totals["handled_events"] += count
        else:
            cursor = await store.conn.execute(
                "SELECT substr(created_at, 1, 10) AS d, COUNT(*) FROM handled_events WHERE created_at >= ? GROUP BY d",
                (since_iso,),
            )
            for row in await cursor.fetchall():
                day = str(row[0] or "")
                count = int(row[1] or 0)
                if day in buckets:
                    buckets[day]["handled_events"] += count
                    totals["handled_events"] += count
    except Exception:
        pass

    events = await store.list_activities(limit=5000)
    recent_activities: list[dict[str, Any]] = []

    for ev in reversed(events):
        if len(recent_activities) >= 24:
            break
        meta = ev.metadata if isinstance(ev.metadata, dict) else {}
        detail = (ev.detail or "").strip()
        if len(detail) > 180:
            detail = detail[:177].rstrip() + "…"
        recent_activities.append(
            {
                "id": ev.id,
                "level": ev.level,
                "kind": ev.kind,
                "title": ev.title,
                "detail": detail,
                "channel": ev.channel,
                "created_at": ev.created_at.astimezone(timezone.utc).isoformat(),
                "code": str(meta.get("code") or "") or None,
                "auto_approve_reason": str(meta.get("auto_approve_reason") or "") or None,
                "held_reason": str(meta.get("held_reason") or "") or None,
                "duration_ms": int(meta["duration_ms"]) if isinstance(meta.get("duration_ms"), (int, float)) else None,
            }
        )

    for ev in events:
        ev_utc = ev.created_at.astimezone(timezone.utc)
        ev_day = ev_utc.date().isoformat()
        if ev_day in heatmap_counts:
            heatmap_counts[ev_day] += 1

        meta = ev.metadata if isinstance(ev.metadata, dict) else {}
        code = str(meta.get("code") or "")
        held = str(meta.get("held_reason") or "")
        auto_reason = str(meta.get("auto_approve_reason") or "")

        if prev_since_dt <= ev_utc < since_dt:
            has_prev_data = True
            prev_totals["total_events"] += 1
            if ev.kind == "approval":
                if code == "YOLO_APPROVED" or auto_reason:
                    prev_totals["auto_approved"] += 1
                elif held == "purchase":
                    prev_totals["purchase_held"] += 1
                elif held == "untrusted":
                    prev_totals["manual_held"] += 1
            elif ev.kind == "push":
                prev_totals["pushes"] += 1
            continue

        if granularity == "hour":
            key = ev_utc.replace(minute=0, second=0, microsecond=0).isoformat().replace("+00:00", "Z")
        else:
            key = ev_day

        if key not in buckets:
            continue

        totals["total_events"] += 1
        buckets[key]["total_events"] += 1
        if ev.level == "error":
            totals["errors"] += 1
        elif ev.level == "warn":
            totals["warnings"] += 1

        if ev.kind == "approval":
            if code == "YOLO_APPROVED" or auto_reason:
                buckets[key]["auto_approved"] += 1
                totals["auto_approved"] += 1
                reason_key = auto_reason or "yolo"
                reason_counts[reason_key] += 1
                dur = meta.get("duration_ms")
                if isinstance(dur, (int, float)) and dur >= 0:
                    approve_durations.append(int(dur))
                for host, origin in _extract_hosts(meta, ev.detail or ""):
                    source_counts[host] += 1
                    source_origins.setdefault(host, origin)
            elif held == "purchase":
                buckets[key]["purchase_held"] += 1
                totals["purchase_held"] += 1
                reason_counts["purchase"] += 1
                for host, origin in _extract_hosts(meta, ev.detail or ""):
                    source_counts[host] += 1
                    source_origins.setdefault(host, origin)
            elif held == "untrusted":
                buckets[key]["manual_held"] += 1
                totals["manual_held"] += 1
                reason_counts["untrusted"] += 1
                for host, origin in _extract_hosts(meta, ev.detail or ""):
                    source_counts[host] += 1
                    source_origins.setdefault(host, origin)
            elif code.startswith("YOLO_") and code != "YOLO_APPROVED":
                buckets[key]["failed"] += 1
                totals["failed"] += 1
        elif ev.kind == "push":
            buckets[key]["pushes"] += 1
            totals["pushes"] += 1
        elif ev.level == "error":
            buckets[key]["failed"] += 1
            totals["failed"] += 1

    top_sources = [
        {"name": name, "count": count, "origin": source_origins.get(name, "detail")}
        for name, count in source_counts.most_common(6)
    ]
    approval_reasons = [
        {"key": key, "label": _REASON_LABELS.get(key, key), "count": count}
        for key, count in reason_counts.most_common(8)
    ]
    avg_auto_approve_ms = (
        round(sum(approve_durations) / len(approve_durations))
        if approve_durations
        else None
    )
    heatmap_days = [{"date": d, "count": heatmap_counts[d]} for d in heatmap_keys]
    active_days = sum(1 for item in heatmap_days if item["count"] > 0)

    return {
        "range_days": range_days,
        "granularity": granularity,
        "timezone": "UTC",
        "generated_at": now.isoformat(),
        "earliest_event_at": earliest_event_at,
        "latest_event_at": latest_event_at,
        "active_days": active_days,
        "avg_auto_approve_ms": avg_auto_approve_ms,
        "trusted_sites_configured": _parse_trusted_sites(trusted_sites),
        "days": [buckets[k] for k in bucket_keys],
        "heatmap_days": heatmap_days,
        "previous_period": prev_totals if has_prev_data else None,
        "totals": totals,
        "top_sources": top_sources,
        "approval_reasons": approval_reasons,
        "recent_activities": recent_activities,
    }


async def load_content_stock(store: StateStore) -> list[dict[str, str]]:
    raw = await store.get_kv(CONTENT_STOCK_KEY)
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    items: list[dict[str, str]] = []
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("text") or "").strip()
        if not text:
            continue
        items.append(
            {
                "id": str(entry.get("id") or os.urandom(6).hex()),
                "folder": str(entry.get("folder") or "Umum").strip() or "Umum",
                "title": str(entry.get("title") or text[:40]).strip()[:80],
                "text": text[:4000],
            }
        )
    return items


async def save_content_stock(store: StateStore, entries: list[Any]) -> list[dict[str, str]]:
    cleaned: list[dict[str, str]] = []
    for entry in entries[:200]:
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("text") or "").strip()
        if not text:
            continue
        cleaned.append(
            {
                "id": str(entry.get("id") or os.urandom(6).hex())[:40],
                "folder": str(entry.get("folder") or "Umum").strip()[:40] or "Umum",
                "title": str(entry.get("title") or text[:40]).strip()[:80],
                "text": text[:4000],
            }
        )
    await store.set_kv(CONTENT_STOCK_KEY, json.dumps(cleaned, ensure_ascii=False))
    return cleaned


def _derive_key(password: str, salt: bytes) -> bytes:
    kdf = Scrypt(salt=salt, length=32, n=2**14, r=8, p=1)
    return kdf.derive(password.encode("utf-8"))


def encrypt_backup_payload(payload: dict[str, Any], password: str) -> dict[str, Any]:
    if len(password) < 4:
        raise ValueError("Password backup minimal 4 karakter")
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = _derive_key(password, salt)
    plaintext = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, None)
    return {
        "format": "muse2gate-backup-v1",
        "kdf": "scrypt",
        "cipher": "aes-256-gcm",
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "data": base64.b64encode(ciphertext).decode("ascii"),
    }


def decrypt_backup_payload(bundle: dict[str, Any], password: str) -> dict[str, Any]:
    if bundle.get("format") != "muse2gate-backup-v1":
        raise ValueError("Format backup tidak dikenali")
    try:
        salt = base64.b64decode(bundle["salt"])
        nonce = base64.b64decode(bundle["nonce"])
        ciphertext = base64.b64decode(bundle["data"])
    except Exception as exc:
        raise ValueError("Isi file backup rusak") from exc
    key = _derive_key(password, salt)
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, None)
    except InvalidTag as exc:
        raise ValueError("Password salah atau data backup berubah") from exc
    decoded = json.loads(plaintext.decode("utf-8"))
    if not isinstance(decoded, dict):
        raise ValueError("Isi backup tidak valid")
    return decoded
