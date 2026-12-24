"""Admin tools (``/admin-api/*``): behind the login gate, 404 without the ``admin`` permission.

The invite-request routes show and act on strangers' email addresses, so like the loop console's
looks at another family they write ``audit_log`` rows (ids and counts only, never an email):
``invite_requests.list`` at most once per admin per ``LIST_AUDIT_EVERY_S`` (the admin page refetches
the list), ``invite_requests.invite``, ``invite_requests.remove`` and
``invite_requests.test_email`` once per action done.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

import mailer
from auth import invite_mail, signup, store
from auth.web import current_family, require_permission, site_origin

router = APIRouter(
    prefix="/admin-api", tags=["admin-api"], dependencies=[Depends(require_permission("admin"))]
)


@router.post("/invites")
def make_invite(
    request: Request,
    _family: str = Depends(current_family),  # unused: test_every_route_declares_its_family
):
    """Make an invite code. The plain code is in this response only; the database keeps a hash."""
    user = getattr(request.state, "user", None)  # None with login off
    conn = store.connect()
    try:
        code, expires = store.create_invite(conn, user.id if user else None)
    finally:
        conn.close()
    return {"code": code, "expires_at": datetime.fromtimestamp(expires, UTC).isoformat()}


LIST_AUDIT_EVERY_S = 600


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")  # the same text as jobs.iso


def _audit(
    conn: sqlite3.Connection,
    request: Request,
    action: str,
    target: str | None,
    detail: dict[str, Any] | None = None,
    at: str | None = None,
) -> None:
    """One ``audit_log`` row for an admin action on invite requests. Ids and counts only."""
    user = getattr(request.state, "user", None)
    conn.execute(
        "INSERT INTO audit_log (family_id, user_id, action, target, detail_json, created_at) "
        "VALUES (NULL,?,?,?,?,?)",
        (
            getattr(user, "id", None),
            action,
            target,
            json.dumps(detail) if detail is not None else None,
            at or _now_iso(),
        ),
    )


def _list_audited_lately(conn: sqlite3.Connection, request: Request) -> bool:
    user = getattr(getattr(request.state, "user", None), "id", None)
    since = (datetime.now(UTC) - timedelta(seconds=LIST_AUDIT_EVERY_S)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    row = conn.execute(
        "SELECT 1 FROM audit_log WHERE action='invite_requests.list' AND user_id IS ? "
        "AND created_at > ? LIMIT 1",
        (user, since),
    ).fetchone()
    return row is not None


@router.get("/invite-requests")
def invite_requests(request: Request, _family: str = Depends(current_family)):
    """Families who asked for an invite on the landing page: waiting ones first. ``notices`` and
    ``mail_missing`` name the settings that keep the operator's notices and the invites from going
    out."""
    conn = store.connect()
    try:
        requests = signup.list_requests(conn)
        if requests and not _list_audited_lately(conn, request):
            _audit(conn, request, "invite_requests.list", None, {"requests": len(requests)})
        return {
            "mode": signup.signup_mode(),
            "requests": requests,
            "notices": {
                "missing": invite_mail.notices_missing(),
                "unsent": invite_mail.unsent_notices(conn),
            },
            "mail_missing": mailer.missing(),
        }
    finally:
        conn.close()


@router.post("/invite-requests/{request_id}/invite")
def send_requested_invite(
    request_id: str, request: Request, _family: str = Depends(current_family)
):
    """Queue an email with a new code for the request. The code itself is never in the response;
    the request's ``mail`` in the list says when the mail server has accepted the email.
    409 ``has_account`` when the email already has an account: nothing is made or mailed."""
    user = getattr(request.state, "user", None)
    conn = store.connect()
    try:
        email = signup.send_invite(
            conn,
            request_id,
            user.id if user else None,
            f"{site_origin(request)}/signup",
            audit=lambda c: _audit(c, request, "invite_requests.invite", request_id),
        )
    except signup.HasAccount:
        raise HTTPException(409, "has_account") from None
    finally:
        conn.close()
    if email is None:
        raise HTTPException(404, "Not Found")
    return {"email": email}


@router.delete("/invite-requests/{request_id}")
def remove_invite_request(
    request_id: str, request: Request, _family: str = Depends(current_family)
):
    conn = store.connect()
    try:
        removed = signup.remove_request(conn, request_id)
        if removed:
            _audit(conn, request, "invite_requests.remove", request_id)
    finally:
        conn.close()
    if not removed:
        raise HTTPException(404, "Not Found")
    return {"ok": True}


@router.post("/test-email")
def send_test_email(request: Request, _family: str = Depends(current_family)):
    """Mail ``ADMIN_NOTIFY_EMAIL`` now and say whether the mail server accepted it. 409
    ``notices_off`` when a setting is missing, 429 ``too_many`` past the limit."""
    if invite_mail.notices_missing():
        raise HTTPException(409, "notices_off")
    if not invite_mail.claim_test(
        lambda c, at: _audit(c, request, invite_mail.TEST_ACTION, None, at=at)
    ):
        raise HTTPException(429, "too_many")
    problem = invite_mail.send_test()
    return {"accepted": problem is None, "problem": problem, "to": invite_mail.operators()}
