"""Closing a family's account (``POST /account/delete``).

The parent types their password and the word ``delete``. The family, every child, every login and
the files on disk go (see ``erasure.py``), the session cookie is cleared and the answer is 200.

Refused:
  - with login off (``AUTH_REQUIRED`` unset): there is no account, so 404;
  - for an admin: the site owner's own account goes through the command line on purpose
    (``python -m auth delete-family``), so that one click cannot lock the owner out;
  - a wrong password (403) counts toward the same lockout as signing in (429 once locked).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

import erasure
from auth import clock, lockout, passwords, service, store
from auth.web import auth_required, clear_session_cookie, client_ip, current_family
from db_utils import get_db_path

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
        if "admin" in store.permissions(conn, user.id):
            raise HTTPException(409, "admin_account")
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
    report = erasure.erase_family(get_db_path(), family)
    clear_session_cookie(response, request)
    return {"deleted": True, **report.as_dict()}
