"""``POST /account/delete``: a parent closes the family's account with their password and the word
``delete``; the family, every child and every login in it go (``erasure.py``) and the session cookie
is cleared. 404 with login off (there is no account); 409 for the login-off family or a family with
an admin login, which close from the command line so one click cannot lock the owner out; a wrong
password counts toward the sign-in lockout."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

import erasure
from auth import clock, lockout, passwords, service, store
from auth.web import auth_required, clear_session_cookie, client_ip, current_family

router = APIRouter(prefix="/account", tags=["account"])


class DeleteAccountBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(max_length=1024)
    confirm: Literal["delete"]


@router.post("/delete")
def delete_account(
    body: DeleteAccountBody,
    request: Request,
    response: Response,
    family: str = Depends(current_family),
):
    if not auth_required():
        raise HTTPException(404, "Not Found")
    user = request.state.user
    conn = store.connect()
    try:
        if not store.family_can_close(conn, family):
            raise HTTPException(409, "use_the_command_line")
        with service.hash_slot() as got:
            if not got:
                return JSONResponse({"detail": "busy"}, status_code=503)
            wait = lockout.reserve(conn, user.username, client_ip(request), clock.now())
            if wait > 0:
                return JSONResponse(
                    {"detail": "too_many_attempts", "retry_after": int(wait)},
                    status_code=429,
                    headers={"Retry-After": str(int(wait))},
                )
            if not passwords.verify_password(body.password, user.password_hash):
                raise HTTPException(403, "wrong_password")
    finally:
        conn.close()
    if erasure.erase_family(family, closable_only=True) is None:  # an admin or login came meanwhile
        raise HTTPException(409, "use_the_command_line")
    clear_session_cookie(response, request)
    return {"deleted": True}
