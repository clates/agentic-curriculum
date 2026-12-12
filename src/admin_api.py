"""Admin tools (``/admin-api/*``): behind the login gate, 404 without the ``admin`` permission."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request

from auth import signup, store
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


@router.get("/invite-requests")
def invite_requests(_family: str = Depends(current_family)):
    """Families who asked for an invite on the landing page: waiting ones first."""
    conn = store.connect()
    try:
        return {"mode": signup.signup_mode(), "requests": signup.list_requests(conn)}
    finally:
        conn.close()


@router.post("/invite-requests/{request_id}/invite")
def send_requested_invite(
    request_id: str, request: Request, _family: str = Depends(current_family)
):
    """Make a code for the request and email it. The code itself is never in the response."""
    user = getattr(request.state, "user", None)
    conn = store.connect()
    try:
        made = signup.send_invite(conn, request_id, user.id if user else None)
    finally:
        conn.close()
    if made is None:
        raise HTTPException(404, "Not Found")
    email, code, expires = made
    signup.mail_invite_later(email, code, expires, f"{site_origin(request)}/signup")
    return {"email": email, "expires_at": datetime.fromtimestamp(expires, UTC).isoformat()}


@router.delete("/invite-requests/{request_id}")
def remove_invite_request(request_id: str, _family: str = Depends(current_family)):
    conn = store.connect()
    try:
        removed = signup.remove_request(conn, request_id)
    finally:
        conn.close()
    if not removed:
        raise HTTPException(404, "Not Found")
    return {"ok": True}
