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


async def build_7day_stats(store: StateStore) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    days = [(now - timedelta(days=offset)).date().isoformat() for offset in range(6, -1, -1)]
    buckets: dict[str, dict[str, Any]] = {
        day: {
            "date": day,
            "auto_approved": 0,
            "manual_held": 0,
            "purchase_held": 0,
            "failed": 0,
            "pushes": 0,
        }
        for day in days
    }
    totals = {
        "auto_approved": 0,
        "manual_held": 0,
        "purchase_held": 0,
        "failed": 0,
        "pushes": 0,
        "total_events": 0,
    }
    events = await store.list_activities(limit=1000)
    for ev in events:
        day = ev.created_at.astimezone(timezone.utc).date().isoformat()
        if day not in buckets:
            continue
        totals["total_events"] += 1
        meta = ev.metadata if isinstance(ev.metadata, dict) else {}
        code = str(meta.get("code") or "")
        held = str(meta.get("held_reason") or "")
        if ev.kind == "approval":
            if code == "YOLO_APPROVED" or meta.get("auto_approve_reason"):
                buckets[day]["auto_approved"] += 1
                totals["auto_approved"] += 1
            elif held == "purchase":
                buckets[day]["purchase_held"] += 1
                totals["purchase_held"] += 1
            elif held == "untrusted":
                buckets[day]["manual_held"] += 1
                totals["manual_held"] += 1
            elif code.startswith("YOLO_") and code != "YOLO_APPROVED":
                buckets[day]["failed"] += 1
                totals["failed"] += 1
        elif ev.kind == "push":
            buckets[day]["pushes"] += 1
            totals["pushes"] += 1
        elif ev.level == "error":
            buckets[day]["failed"] += 1
            totals["failed"] += 1

    return {"days": [buckets[d] for d in days], "totals": totals}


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
