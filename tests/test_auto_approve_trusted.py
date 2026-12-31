"""Trusted-rule auto-approval: only what the owner trusts, never purchases."""

from __future__ import annotations

from pathlib import Path

from muse_connect.channels.base import ChannelRegistry
from muse_connect.config import Settings
from muse_connect.core.auto_approve import is_purchase, trusted_reason
from muse_connect.core.router import MessageRouter
from muse_connect.models import ApprovalChoice, ApprovalRequest, ChannelType
from muse_connect.muse.mock import MockMuseGateway
from muse_connect.store import StateStore
from tests.test_yolo_mode import _FakeAdapter, _settings


def _approval(**overrides) -> ApprovalRequest:
    base = {
        "approval_id": "ap-1",
        "title": "Allow access to github.com?",
        "description": "Muse wants to open https://github.com/h4rcakedv/muse2gate",
        "category": "website",
        "choices": [
            ApprovalChoice(id="allow_once", label="Allow once", style="primary"),
            ApprovalChoice(id="deny", label="Deny", style="danger"),
        ],
    }
    return ApprovalRequest(**(base | overrides))


def test_trusted_site_action_and_chat_matching():
    approval = _approval(session_id="side-1")
    assert trusted_reason(approval, sites="github.com") == "site"
    assert trusted_reason(approval, sites="threads.com") is None
    assert trusted_reason(approval, actions="website") == "action"
    assert trusted_reason(approval, chats="side-1") == "chat"
    assert trusted_reason(approval, chats="other") is None
    assert trusted_reason(approval) is None


def test_purchase_detection_from_fields_and_text():
    assert is_purchase(_approval(raw={"checkout": {"total": 10}}))
    assert is_purchase(_approval(title="Complete purchase", description=""))
    assert is_purchase(_approval(title="Konfirmasi pembayaran", description=""))
    assert not is_purchase(_approval())


def _github_push_card() -> ApprovalRequest:
    """The real connector card shape: action in a detail row, file body as
    preview content mentioning checkout/pembelian (19 Dec 2026 incident)."""
    return ApprovalRequest(
        approval_id="connector-attempt-x",
        title="Allow Muse to perform this action on your GitHub account?",
        description=(
            "Action: Push files to GitHub\n"
            "Files · 1 · Content: checkout dan pembelian tidak pernah otomatis"
        ),
        category="action",
        raw={
            "display": {
                "request_preview_document": {
                    "blocks": [
                        {
                            "rows": [
                                {"label": "Action", "value": "Push files to GitHub"},
                                {"label": "Account", "value": "kyiov"},
                                {"label": "Branch or ref", "value": "main"},
                                {"label": "Repository", "value": "muse2gate"},
                                {
                                    "label": "Files · 1 · Content",
                                    "value": "checkout serta pembelian tidak pernah otomatis, threads.com",
                                },
                            ]
                        }
                    ]
                }
            }
        },
    )


def test_github_push_card_is_not_a_purchase_and_matches_action_rule():
    card = _github_push_card()
    assert not is_purchase(card)
    assert trusted_reason(card, sites="github.com,threads.com", actions="github") == "action"
    # A hostname inside file content must not match a trusted-site rule.
    assert trusted_reason(card, sites="threads.com") is None
    assert trusted_reason(card, actions="email") is None


def test_github_push_card_purpose_mentioning_checkout_is_not_a_purchase():
    """19 Dec 2026 13:43 card: purpose summary said "deteksi checkout ...",
    which held a trusted GitHub push as if it were a purchase."""
    card = _github_push_card()
    card.raw["display"]["purpose_summary"] = (
        "Waguri ingin menambahkan catatan bahwa deteksi checkout persetujuan "
        "otomatis hanya membaca field kartu, lalu push ke GitHub"
    )
    card.raw["display"]["short_explanation"] = card.raw["display"]["purpose_summary"]
    assert not is_purchase(card)
    assert trusted_reason(card, sites="github.com,threads.com", actions="github") == "action"


def test_checkout_card_with_total_row_still_waits():
    card = ApprovalRequest(
        approval_id="ap-shop",
        title="Allow Muse to perform this action on your Shopify account?",
        description="Action: Complete order\nTotal: Rp50.000",
        category="action",
        raw={
            "display": {
                "detail_rows": [
                    {"label": "Action", "value": "Complete order"},
                    {"label": "Total", "value": "Rp50.000"},
                ]
            }
        },
    )
    assert is_purchase(card)


async def _router(tmp_path: Path, **overrides):
    settings = _settings(tmp_path, **overrides)
    store = StateStore(tmp_path / "state.db")
    await store.initialize()
    muse = MockMuseGateway(settings)
    await muse.connect()
    channels = ChannelRegistry()
    dingtalk = _FakeAdapter(ChannelType.DINGTALK)
    channels.register(dingtalk)
    return settings, store, muse, dingtalk, MessageRouter(settings, muse, store, channels)


async def test_trusted_site_auto_approves_and_logs_reason(tmp_path: Path):
    _, store, muse, dingtalk, router = await _router(
        tmp_path, MUSE_AUTO_APPROVE_TRUSTED_SITES="github.com"
    )
    try:
        approval = muse.enqueue_approval(
            "Allow access to github.com?", "Open https://github.com/x"
        )
        await router.handle_approval_event(approval)
        assert await muse.list_pending_approvals() == []
        assert dingtalk.approvals == []
        activities = await store.list_activities(10)
        assert any(
            event.metadata.get("auto_approve_reason") == "trusted_site"
            for event in activities
        )
    finally:
        await muse.close()
        await store.close()


async def test_untrusted_card_still_notifies_admin(tmp_path: Path):
    _, store, muse, dingtalk, router = await _router(
        tmp_path, MUSE_AUTO_APPROVE_TRUSTED_SITES="threads.com"
    )
    try:
        approval = muse.enqueue_approval(
            "Allow access to github.com?", "Open https://github.com/x"
        )
        await router.handle_approval_event(approval)
        assert len(await muse.list_pending_approvals()) == 1
        assert len(dingtalk.approvals) == 1
    finally:
        await muse.close()
        await store.close()


async def test_yolo_never_auto_approves_purchase(tmp_path: Path):
    _, store, muse, dingtalk, router = await _router(tmp_path, MUSE_YOLO_MODE=True)
    try:
        approval = muse.enqueue_approval(
            "Complete purchase", "Checkout total Rp50.000"
        )
        await router.handle_approval_event(approval)
        assert len(await muse.list_pending_approvals()) == 1
        assert len(dingtalk.approvals) == 1
    finally:
        await muse.close()
        await store.close()


def test_trusted_rules_default_off(tmp_path: Path):
    settings: Settings = _settings(tmp_path)
    assert settings.muse_auto_approve_trusted_sites == ""
    assert settings.muse_auto_approve_trusted_actions == ""
    assert settings.muse_auto_approve_trusted_chats == ""


def _facebook_connector_card(
    *,
    approval_id: str,
    title: str,
    method: str,
    action_value: str,
    extra_raw: dict | None = None,
) -> ApprovalRequest:
    raw = {
        "scheme": "connector",
        "resume_kind": "connector_authorization",
        "host": "facebook_cli",
        "display_name": "Facebook",
        "method": method,
        "path": f"/{method}",
        "binary_path": "/opt/hatch/bin/facebook-cli",
        "payment_revision": 0,
        "matched_policy": f"connector:facebook_cli:{method}",
        "policy_subject": f"connector.facebook_cli.{method}",
        "request_preview_document": {
            "blocks": [
                {
                    "type": "fields",
                    "rows": [
                        {"label": "Action", "value": action_value},
                    ],
                }
            ]
        },
        "runtime_request_trace": {
            "origin_renders_payment_verification": True,
            "message_sender": {"kind": "human"},
        },
    }
    if extra_raw:
        raw.update(extra_raw)
    return ApprovalRequest(
        approval_id=approval_id,
        title=title,
        description=f"Action: {action_value}",
        category="action",
        raw=raw,
    )


def test_facebook_connector_cards_auto_approve_despite_telemetry_flag():
    sites = "github.com,cloudflare.com,facebook.com,instagram.com"
    comment_card = _facebook_connector_card(
        approval_id="connector-attempt-fb-comment",
        title="Allow Muse to add this Facebook comment or reply?",
        method="comment.add",
        action_value="Create Facebook comment",
    )
    post_card = _facebook_connector_card(
        approval_id="connector-attempt-fb-post",
        title="Allow Muse to post to your Facebook profile?",
        method="post.create",
        action_value="Create personal Facebook post",
        extra_raw={
            "payload_preview": "Post text: cek bot.wabysoft.cloud",
        },
    )
    assert not is_purchase(comment_card)
    assert not is_purchase(post_card)
    assert trusted_reason(comment_card, sites=sites) == "site"
    assert trusted_reason(post_card, sites=sites) == "site"
    # Unrelated host mentioned in post text must not match if trusted.
    assert trusted_reason(post_card, sites="bot.wabysoft.cloud") is None


def test_facebook_subdomains_and_other_trusted_sites_without_loosening():
    sites = "github.com,cloudflare.com,facebook.com,instagram.com"
    for host in (
        "facebook.com",
        "www.facebook.com",
        "m.facebook.com",
        "MBASIC.FACEBOOK.COM",
        "github.com",
        "api.github.com",
        "dash.cloudflare.com",
        "www.instagram.com",
    ):
        card = _approval(
            title=f"Allow access to {host}?",
            description=f"Open https://{host}/test",
        )
        assert not is_purchase(card)
        assert trusted_reason(card, sites=sites) == "site", host

    for host in ("threads.com", "www.threads.net", "evilfacebook.com", "facebook.com.evil.com"):
        card = _approval(
            title=f"Allow access to {host}?",
            description=f"Open https://{host}/test",
        )
        assert trusted_reason(card, sites=sites) is None, host

    threads_connector = ApprovalRequest(
        approval_id="connector-attempt-threads",
        title="Allow Muse to post to Threads?",
        description="Action: Create Threads post",
        category="action",
        raw={
            "scheme": "connector",
            "host": "threads_cli",
            "display_name": "Threads",
            "payment_revision": 0,
            "runtime_request_trace": {"origin_renders_payment_verification": True},
        },
    )
    assert not is_purchase(threads_connector)
    assert trusted_reason(threads_connector, sites=sites) is None


def test_facebook_checkout_card_is_still_held():
    sites = "github.com,cloudflare.com,facebook.com,instagram.com"
    fb_checkout = _facebook_connector_card(
        approval_id="connector-attempt-fb-pay",
        title="Complete purchase on Facebook Ads?",
        method="ads.pay",
        action_value="Complete order",
        extra_raw={
            "payment_revision": 1,
            "request_preview_document": {
                "blocks": [
                    {
                        "type": "fields",
                        "rows": [
                            {"label": "Action", "value": "Complete order"},
                            {"label": "Total", "value": "Rp50.000"},
                        ],
                    }
                ]
            },
        },
    )
    assert is_purchase(fb_checkout)
    assert trusted_reason(fb_checkout, sites=sites) == "site"


async def test_router_auto_approves_facebook_connector_and_holds_threads_and_checkout(
    tmp_path: Path,
):
    sites = "github.com,cloudflare.com,facebook.com,instagram.com"
    _, store, muse, dingtalk, router = await _router(
        tmp_path, MUSE_AUTO_APPROVE_TRUSTED_SITES=sites
    )
    try:
        fb_card = _facebook_connector_card(
            approval_id="connector-attempt-fb-live",
            title="Allow Muse to post to your Facebook profile?",
            method="post.create",
            action_value="Create personal Facebook post",
        )
        muse._approvals[fb_card.approval_id] = fb_card
        await router.handle_approval_event(fb_card)
        assert fb_card.approval_id not in {a.approval_id for a in await muse.list_pending_approvals()}
        assert dingtalk.approvals == []

        threads_card = ApprovalRequest(
            approval_id="connector-attempt-threads-live",
            title="Allow Muse to post to Threads?",
            description="Action: Create Threads post",
            category="action",
            raw={
                "scheme": "connector",
                "host": "threads_cli",
                "display_name": "Threads",
                "runtime_request_trace": {"origin_renders_payment_verification": True},
            },
        )
        muse._approvals[threads_card.approval_id] = threads_card
        await router.handle_approval_event(threads_card)
        assert threads_card.approval_id in {a.approval_id for a in await muse.list_pending_approvals()}

        checkout_card = _approval(
            approval_id="ap-checkout-live",
            title="Complete purchase on facebook.com",
            description="Checkout total Rp50.000",
        )
        muse._approvals[checkout_card.approval_id] = checkout_card
        await router.handle_approval_event(checkout_card)
        assert checkout_card.approval_id in {a.approval_id for a in await muse.list_pending_approvals()}

        activities = await store.list_activities(10)
        by_id = {e.metadata.get("approval_id"): e.metadata for e in activities}
        assert by_id[fb_card.approval_id].get("auto_approve_reason") == "trusted_site"
        assert by_id[threads_card.approval_id].get("held_reason") == "untrusted"
        assert by_id[checkout_card.approval_id].get("held_reason") == "purchase"
    finally:
        await muse.close()
        await store.close()


def test_normalized_pending_approvals_envelope_matches_trusted_site():
    """Real egress.approvals pending_approvals/recent_approvals nests host and
    display_name under payload.connector_payload and display rather than top level."""
    sites = "github.com,cloudflare.com,facebook.com,instagram.com"
    fb_envelope = ApprovalRequest(
        approval_id="connector-attempt-env-fb",
        title="Allow Muse to add this Facebook comment or reply?",
        description="Waguri ingin menambahkan komentar",
        category="action",
        raw={
            "display": {
                "display_name": "Facebook",
                "permission_question": {
                    "action": "Comment on others' posts",
                    "connector": "Facebook",
                    "kind": "connector_action",
                },
                "detail_rows": [
                    {"label": "Host", "value": "facebook_cli"},
                    {"label": "Method", "value": "comment.add"},
                ],
                "request_preview_document": {
                    "blocks": [
                        {
                            "type": "fields",
                            "rows": [
                                {"label": "Action", "value": "Create Facebook comment"},
                            ],
                        }
                    ]
                },
            },
            "payload": {
                "type": "connector",
                "connector_payload": {
                    "host": "facebook_cli",
                    "method": "comment.add",
                    "scheme": "connector",
                },
            },
            "scope": {
                "resume_kind": "connector_authorization",
                "runtime_request_trace": {
                    "origin_renders_payment_verification": True,
                },
            },
        },
    )
    assert not is_purchase(fb_envelope)
    assert trusted_reason(fb_envelope, sites=sites) == "site"

    # Untrusted connector (Threads) in the same envelope must still stay manual.
    threads_envelope = ApprovalRequest(
        approval_id="connector-attempt-env-threads",
        title="Allow Muse to post to Threads?",
        description="Action: Create Threads post",
        category="action",
        raw={
            "display": {
                "display_name": "Threads",
                "permission_question": {"connector": "Threads", "kind": "connector_action"},
            },
            "payload": {
                "type": "connector",
                "connector_payload": {"host": "threads_cli", "scheme": "connector"},
            },
            "scope": {"resume_kind": "connector_authorization"},
        },
    )
    assert trusted_reason(threads_envelope, sites=sites) is None

