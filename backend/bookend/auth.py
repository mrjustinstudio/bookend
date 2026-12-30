"""Who is signed in, and the FastAPI dependencies that guard every API route.

A browser carries its Bookend key in the session cookie; the phone apps send
it as ``Authorization: Bearer <key>``. Only the key's SHA-256 is stored.

- ``current_sign_in``: the signed-in device (with its Audiobookshelf keys).
- ``current_account``: the person signed in on it.
- ``require_admin``: the same, when they're an Audiobookshelf admin.

Audiobookshelf stays in charge of who may sign in. Every ``RECHECK_SECONDS``
each device asks it again who its person is, and admin pages ask every
``ADMIN_RECHECK_SECONDS``: someone turned off, removed or no longer an admin
in Audiobookshelf itself loses that in Bookend too, even on pages that never
call Audiobookshelf (comics, settings, the Users page).
"""

from __future__ import annotations

import hashlib
import time

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_session
from .models import Account, SignIn
from .services import pictures
from .words import tr

COOKIE = "bookend_session"
# Don't write "last used" to the database on every request.
TOUCH_EVERY = 300
# How often a device checks with Audiobookshelf that its person may still
# use Bookend, and as what (seconds).
RECHECK_SECONDS = 600
ADMIN_RECHECK_SECONDS = 60


def client_ip(request: Request) -> str:
    # Behind a trusted reverse proxy uvicorn has already put the visitor's
    # address here (proxy_headers + forwarded_allow_ips).
    return request.client.host if request.client else "unknown"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def token_from_request(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    if header[:7].lower() == "bearer ":
        return header[7:].strip() or None
    return request.cookies.get(COOKIE)


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_idle_days * 86400,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        COOKIE, path="/", httponly=True, samesite="lax", secure=request.url.scheme == "https"
    )


def sign_in_from_request(request: Request, db: Session) -> SignIn | None:
    token = token_from_request(request)
    if not token or len(token) > 256:
        return None
    row = db.scalar(select(SignIn).where(SignIn.token_hash == hash_token(token)))
    if row is None:
        return None
    now = int(time.time())
    if now - row.last_used_at > settings.session_idle_days * 86400:
        db.delete(row)
        db.commit()
        return None
    if now - row.last_used_at > TOUCH_EVERY:
        row.last_used_at = now
        row.last_ip = client_ip(request)
        db.commit()
    return row


def _checks(request: Request) -> dict[int, float]:
    return request.app.state.abs_checks


def mark_checked(request: Request, row: SignIn) -> None:
    """Audiobookshelf has just confirmed this device's person (at sign-in)."""
    _checks(request)[row.id] = time.monotonic()


def recheck(request: Request, db: Session, row: SignIn, *, within: float, strict: bool) -> None:
    """Ask Audiobookshelf who this device's person is, if nobody has in the
    last ``within`` seconds, and pick up what changed there. Ends the sign-in
    when Audiobookshelf won't have them any more. When Audiobookshelf can't
    be reached, carries on with what Bookend knew, unless ``strict``."""
    from .services import signin  # here: signin imports this module
    from .services.abs import AbsError

    checks = _checks(request)
    now = time.monotonic()
    last = checks.get(row.id)
    if last is not None and now - last < within:
        return
    signed_out = HTTPException(status_code=401, detail=tr("Your sign-in has ended. Please sign in again."))
    transport = request.app.state.abs_transport
    try:
        user = signin.call_abs(db, row, lambda abs_: abs_.me(), ip=client_ip(request), transport=transport)
    except signin.SignedOut:
        checks.pop(row.id, None)
        raise signed_out from None
    except AbsError:
        if strict:
            raise HTTPException(
                status_code=503,
                detail=tr("Can't reach Audiobookshelf to check your account. Try again soon."),
            ) from None
        return
    account = row.account
    if user.get("id") != account.abs_user_id or not user.get("is_active", True):
        checks.pop(row.id, None)
        signin.end_sign_in(db, row)
        raise signed_out
    account.username = user.get("username") or account.username
    account.abs_type = user.get("type") or account.abs_type
    account.can_download = bool(user.get("can_download"))
    db.commit()
    checks[row.id] = now


def current_sign_in(request: Request, db: Session = Depends(get_session)) -> SignIn:
    row = sign_in_from_request(request, db)
    if row is None:
        raise HTTPException(status_code=401, detail=tr("Please sign in."))
    recheck(request, db, row, within=RECHECK_SECONDS, strict=False)
    # The covers this person chose, for main.PersonalCovers to show.
    request.state.chosen_pictures = pictures.mine(db, row.account_id)
    return row


def current_account(sign_in: SignIn = Depends(current_sign_in)) -> Account:
    return sign_in.account


def require_admin(
    request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> Account:
    recheck(request, db, row, within=ADMIN_RECHECK_SECONDS, strict=True)
    if not row.account.is_admin:
        raise HTTPException(status_code=403, detail=tr("Only admins can do that."))
    return row.account
