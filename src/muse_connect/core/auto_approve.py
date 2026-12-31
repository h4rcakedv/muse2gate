"""Trusted-rule matching for automatic approval, inspired by muse-auto-approve.

The gateway already receives approval cards from Muse and can decide them
server-side (egress.approvals / egress.approval.decide). This module only
decides *whether* a card may be approved automatically:

- checkout/purchase cards are never auto-approved, whatever the mode;
- "allow everything" (YOLO) approves the rest;
- trusted rules approve only cards whose site, action, or chat the owner
  listed. Empty rules mean the feature is off.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from muse_connect.models import ApprovalRequest

_PURCHASE_KEY = re.compile(r"checkout|purchase|payment|billing|order_total|amount_due", re.I)
_PURCHASE_TEXT = re.compile(
    r"\b(checkout|purchase|payment|pembelian|pembayaran|place (?:an )?order|"
    r"complete (?:the )?purchase|pay now|buy now|bayar sekarang|beli sekarang)\b",
    re.I,
)
# Purpose explanations describe *why* in free text: "fix checkout detection"
# is not a checkout. Only strong spend phrases count there; bare words like
# checkout/payment in an explanation must not hold a trusted card.
_PURCHASE_STRONG = re.compile(
    r"\b(place (?:an )?order|complete (?:the )?(?:purchase|order|checkout)|"
    r"pay now|buy now|bayar sekarang|beli sekarang|confirm (?:the )?payment|"
    r"konfirmasi pembayaran)\b",
    re.I,
)
_EXPLANATION_KEYS = {"short_explanation", "purpose_summary", "scope_summary"}
_HOST = re.compile(r"(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})(?::\d+)?(?:[/?#\s]|$)", re.I)


def parse_rules(value: str) -> list[str]:
    return [part.strip().casefold() for part in re.split(r"[,\n;]", value or "") if part.strip()]


def _walk(value: Any, key: str = ""):
    yield key, value
    if isinstance(value, dict):
        for child_key, child in value.items():
            yield from _walk(child, str(child_key))
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child, key)


# Display preview subtrees carry the *content* being acted on (file bodies,
# message drafts, ...). Words like "checkout" inside a file being pushed to
# GitHub must not turn that card into a purchase, and a hostname mentioned in
# file content must not match a trusted-site rule. Only the card's own
# structured fields and summaries describe the action itself.
_PREVIEW_KEYS = {"request_preview_document", "detail_rows"}
# Request tracing/telemetry metadata (for example Android client capability
# flags like origin_renders_payment_verification) describes the caller, not
# the approval action itself.
_IGNORED_SUBTREES = _PREVIEW_KEYS | {"runtime_request_trace"}
# Connector cards identify the service by connector name (for example
# host="facebook_cli", display_name="Facebook") rather than a domain URL.
_CONNECTOR_SITE_ALIASES = {
    "facebook": "facebook.com",
    "facebook_cli": "facebook.com",
    "facebook-cli": "facebook.com",
    "github": "github.com",
    "github_cli": "github.com",
    "github-cli": "github.com",
    "cloudflare": "cloudflare.com",
    "cloudflare_cli": "cloudflare.com",
    "cloudflare-cli": "cloudflare.com",
    "instagram": "instagram.com",
    "instagram_cli": "instagram.com",
    "instagram-cli": "instagram.com",
}


def _walk_card(value: Any, key: str = ""):
    """Walk raw card data, skipping display-preview and telemetry subtrees."""
    yield key, value
    if isinstance(value, dict):
        for child_key, child in value.items():
            if str(child_key).casefold() in _IGNORED_SUBTREES:
                continue
            yield from _walk_card(child, str(child_key))
    elif isinstance(value, list):
        for child in value:
            yield from _walk_card(child, key)


def _detail_rows(raw: dict[str, Any]) -> list[tuple[str, str]]:
    display = raw.get("display") if isinstance(raw.get("display"), dict) else {}
    rows: list[tuple[str, str]] = []

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            label, val = value.get("label"), value.get("value")
            if isinstance(label, str) and isinstance(val, str):
                rows.append((label, val))
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(raw.get("request_preview_document"))
    collect(raw.get("detail_rows"))
    collect(display.get("request_preview_document"))
    collect(display.get("detail_rows"))
    return rows


# Raw string fields that describe the action itself (not its content).
_SUMMARY_KEYS = {
    "title",
    "summary_title",
    "category",
    "kind",
    "permission_type",
    "permission",
    "action",
    "action_description",
    "action_label",
    "connector",
    "tool",
    "display_name",
    "short_explanation",
    "purpose_summary",
    "scope_summary",
    "host",
    "hostname",
    "site",
    "domain",
    "origin",
    "url",
    "path",
}
_TOTAL_LABEL = re.compile(r"\b(total|amount|harga|bayar|payment|checkout)\b", re.I)
_MONEY_VALUE = re.compile(r"(?:rp|idr|usd|\$|€|£)\s?[\d.,]+|[\d.,]+\s?(?:rp|idr|usd)", re.I)


def is_purchase(approval: ApprovalRequest) -> bool:
    """True when the card spends money; such cards always wait for the owner.

    Only structured purchase fields, the card title/category, its own
    summaries, and total/amount detail rows count. Preview content (for
    example the body of a file being pushed) is never scanned: a changelog
    mentioning "checkout" is not a checkout.
    """
    for key, value in _walk_card(approval.raw):
        if _PURCHASE_KEY.search(key) and value not in (None, "", False, 0, [], {}):
            return True
        if isinstance(value, str) and key.casefold() in _SUMMARY_KEYS:
            pattern = (
                _PURCHASE_STRONG
                if key.casefold() in _EXPLANATION_KEYS
                else _PURCHASE_TEXT
            )
            if pattern.search(value):
                return True
    for label, value in _detail_rows(approval.raw):
        if _PURCHASE_TEXT.search(label):
            return True
        if _TOTAL_LABEL.search(label) and _MONEY_VALUE.search(value):
            return True
    text = f"{approval.category}\n{approval.title}"
    if not _detail_rows(approval.raw):
        # Without preview details the description is the card's own summary.
        text += f"\n{approval.description}"
    return bool(_PURCHASE_TEXT.search(text))


def _is_connector_card(approval: ApprovalRequest) -> bool:
    raw = approval.raw if isinstance(approval.raw, dict) else {}
    payload = raw.get("payload") if isinstance(raw.get("payload"), dict) else {}
    connector_payload = (
        payload.get("connector_payload")
        if isinstance(payload.get("connector_payload"), dict)
        else {}
    )
    scope = raw.get("scope") if isinstance(raw.get("scope"), dict) else {}
    return (
        str(raw.get("scheme") or "").casefold() == "connector"
        or str(raw.get("resume_kind") or "").casefold() == "connector_authorization"
        or str(payload.get("type") or "").casefold() == "connector"
        or str(connector_payload.get("scheme") or "").casefold() == "connector"
        or str(scope.get("resume_kind") or "").casefold() == "connector_authorization"
        or str(approval.approval_id or "").startswith("connector-attempt-")
    )


def _hosts(approval: ApprovalRequest) -> set[str]:
    hosts: set[str] = set()
    raw = approval.raw if isinstance(approval.raw, dict) else {}
    if _is_connector_card(approval):
        payload = raw.get("payload") if isinstance(raw.get("payload"), dict) else {}
        connector_payload = (
            payload.get("connector_payload")
            if isinstance(payload.get("connector_payload"), dict)
            else {}
        )
        display = raw.get("display") if isinstance(raw.get("display"), dict) else {}
        permission_question = (
            display.get("permission_question")
            if isinstance(display.get("permission_question"), dict)
            else {}
        )
        for value in (
            raw.get("host"),
            raw.get("display_name"),
            connector_payload.get("host"),
            display.get("display_name"),
            permission_question.get("connector"),
        ):
            if isinstance(value, str):
                alias = _CONNECTOR_SITE_ALIASES.get(value.strip().casefold())
                if alias:
                    hosts.add(alias)
    texts = [approval.title]
    if not _detail_rows(approval.raw):
        texts.append(approval.description)
    for key, value in _walk_card(approval.raw):
        if isinstance(value, str) and key.casefold() in _SUMMARY_KEYS:
            texts.append(value)
            if key.casefold() in {"host", "hostname", "site", "domain", "origin", "url"}:
                host = urlsplit(value if "://" in value else f"//{value}").hostname
                if host:
                    hosts.add(host.casefold())
    for text in texts:
        hosts.update(match.casefold() for match in _HOST.findall(text))
    return hosts


def _site_matches(rule: str, hosts: set[str]) -> bool:
    rule = rule.removeprefix("*.").removeprefix("www.")
    return any(host == rule or host.endswith(f".{rule}") for host in hosts)


def _connector_identity(approval: ApprovalRequest) -> tuple[str | None, str | None]:
    raw = approval.raw if isinstance(approval.raw, dict) else {}
    payload = raw.get("payload") if isinstance(raw.get("payload"), dict) else {}
    cp = (
        payload.get("connector_payload")
        if isinstance(payload.get("connector_payload"), dict)
        else {}
    )
    host = raw.get("host") or cp.get("host")
    method = raw.get("method") or cp.get("method")
    if not host or not method:
        for label, value in _detail_rows(raw):
            key = label.strip().casefold()
            if not host and key == "host":
                host = value
            elif not method and key == "method":
                method = value
    norm_host = host.strip().casefold() if isinstance(host, str) and host.strip() else None
    norm_method = method.strip().casefold() if isinstance(method, str) and method.strip() else None
    return norm_host, norm_method


def _method_rule_matches(rule: str, host: str | None, method: str | None) -> bool:
    if ":" not in rule or not host:
        return False
    rule_host, _, rule_method = rule.partition(":")
    rule_host = rule_host.strip().casefold()
    rule_method = rule_method.strip().casefold()
    if not rule_host or not rule_method:
        return False
    host_ok = rule_host in {"*", host}
    if not host_ok:
        return False
    if rule_method == "*":
        return True
    return bool(method) and (method == rule_method or method.startswith(f"{rule_method}."))


def _action_text(approval: ApprovalRequest) -> str:
    parts = [approval.category, approval.title]
    for key, value in _walk_card(approval.raw):
        if isinstance(value, str) and key.casefold() in {
            "category",
            "kind",
            "permission_type",
            "permission",
            "action",
            "action_description",
            "action_label",
            "connector",
            "tool",
            "display_name",
        }:
            parts.append(value)
    # Connector cards name the action in a detail row, e.g.
    # "Action: Push files to GitHub" (other rows carry content, not actions).
    for label, value in _detail_rows(approval.raw):
        if label.strip().casefold() in {"action", "aksi", "tindakan"}:
            parts.append(value)
    host, method = _connector_identity(approval)
    if host and method:
        parts.append(f"{host}:{method}")
    return "\n".join(parts).casefold()


def trusted_reason(
    approval: ApprovalRequest,
    *,
    sites: str = "",
    actions: str = "",
    chats: str = "",
) -> str | None:
    """Return which trusted rule matched ("site"/"action"/"chat"), or None."""
    if approval.session_id and approval.session_id.casefold() in parse_rules(chats):
        return "chat"
    action_rules = parse_rules(actions)
    if action_rules:
        host, method = _connector_identity(approval)
        if any(_method_rule_matches(rule, host, method) for rule in action_rules):
            return "action"
        text = _action_text(approval)
        if any(":" not in rule and rule in text for rule in action_rules):
            return "action"
    site_rules = parse_rules(sites)
    if site_rules and any(_site_matches(rule, _hosts(approval)) for rule in site_rules):
        return "site"
    return None


def diagnose_approval(
    approval: ApprovalRequest,
    *,
    yolo_mode: bool = False,
    sites: str = "",
    actions: str = "",
    chats: str = "",
) -> dict[str, Any]:
    purchase = is_purchase(approval)
    host, method = _connector_identity(approval)
    reason = None if purchase else ("yolo" if yolo_mode else trusted_reason(
        approval, sites=sites, actions=actions, chats=chats
    ))
    return {
        "approval_id": approval.approval_id,
        "title": approval.title,
        "category": approval.category,
        "session_id": approval.session_id,
        "is_purchase": purchase,
        "hosts": sorted(_hosts(approval)),
        "connector": host,
        "method": method,
        "connector_method": f"{host}:{method}" if host and method else None,
        "decision": "manual" if (purchase or not reason) else "auto_approve",
        "reason": "purchase" if purchase else (reason or "untrusted"),
    }


def auto_approve_enabled(settings: Any) -> bool:
    return bool(
        settings.muse_yolo_mode
        or parse_rules(settings.muse_auto_approve_trusted_sites)
        or parse_rules(settings.muse_auto_approve_trusted_actions)
        or parse_rules(settings.muse_auto_approve_trusted_chats)
    )
