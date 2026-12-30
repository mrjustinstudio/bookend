"""Sign in and out with your Audiobookshelf account, and change your password."""

from __future__ import annotations

import logging
import secrets
import time
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import urlbase
from ..auth import (
    clear_session_cookie,
    client_ip,
    current_account,
    current_sign_in,
    hash_token,
    mark_checked,
    set_session_cookie,
    sign_in_from_request,
)
from ..db import get_session
from ..models import Account, SignIn
from ..services import signin
from ..services.abs import AbsAuthError, AbsBusyError, AbsError
from ..words import tr, tr_n
from .bounds import RowId
from .common import abs_args, account_out, password_problem, signed_out

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str = Field(max_length=128)
    password: str = Field(max_length=256)
    # The phone apps name the device and ask for their key in the answer;
    # browsers get it as a cookie instead.
    device: str | None = Field(default=None, max_length=128)
    want_token: bool = False


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


# How long a phone's one-time pass into Bookend's web pages lasts (seconds).
PAGE_PASS_SECONDS = 60
PAGE_PASS_MAX = 500


def _throttle(request: Request):
    return request.app.state.login_throttle


def start_try(request: Request, username: str | None) -> None:
    """Count a password try for this address and user name, or refuse it
    when they've had too many wrong ones."""
    wait = _throttle(request).attempt(client_ip(request), username)
    if wait:
        minutes = max(1, (wait + 59) // 60)
        raise HTTPException(
            status_code=429,
            detail=tr_n(
                minutes,
                "Too many wrong passwords. Try again in {n} minute.",
                "Too many wrong passwords. Try again in {n} minutes.",
            ),
            headers={"Retry-After": str(wait)},
        )


def try_succeeded(request: Request, username: str | None) -> None:
    _throttle(request).succeeded(client_ip(request), username)


def forgive_try(request: Request, username: str | None) -> None:
    """The try never reached a password check: don't count it."""
    _throttle(request).forgive(client_ip(request), username)


@router.get("/status")
def status(request: Request, db: Session = Depends(get_session)) -> dict:
    row = sign_in_from_request(request, db)
    if row:
        return {"user": account_out(row.account, db), "first_run": False}
    # The sign-in page says who may sign in first on a new server.
    return {"user": None, "first_run": signin.first_run(db)}


@router.post("/login")
def login(
    body: Credentials, request: Request, response: Response, db: Session = Depends(get_session)
) -> dict:
    ip = client_ip(request)
    username = body.username.strip()
    if not username or not body.password:
        raise HTTPException(status_code=422, detail=tr("Type your user name and password."))
    start_try(request, username)
    try:
        row, token = signin.sign_in(db, username, body.password, device=body.device, **abs_args(request))
    except AbsAuthError:
        # Reviewed: logs the address only, never the name or password typed.
        # nosemgrep: python.lang.security.audit.logging.logger-credential-leak.python-logger-credential-disclosure
        log.warning("Wrong user name or password from %s", ip)
        raise HTTPException(status_code=401, detail=tr("Wrong user name or password.")) from None
    except signin.NotSetUpError as e:
        forgive_try(request, username)  # the password was right
        log.warning("%s tried to sign in before an admin set Bookend up", username)
        raise HTTPException(status_code=403, detail=str(e)) from None
    except AbsBusyError as e:
        forgive_try(request, username)
        raise HTTPException(status_code=429, detail=str(e)) from None
    except AbsError as e:
        forgive_try(request, username)
        log.error("Sign-in failed: %s", e)
        raise HTTPException(status_code=502, detail=str(e)) from None
    try_succeeded(request, username)
    mark_checked(request, row)
    set_session_cookie(response, request, token)
    out = {"user": account_out(row.account, db)}
    if body.want_token:
        out["token"] = token
    return out


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_session)) -> dict:
    row = sign_in_from_request(request, db)
    if row is not None:
        signin.sign_out(db, row, **abs_args(request))
    clear_session_cookie(response, request)
    return {"ok": True}


@router.get("/me")
def me(
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Check with Audiobookshelf that this sign-in still works, and pick up
    any change made there (name, admin, "Can download")."""
    try:
        user = signin.call_abs(db, row, lambda abs_: abs_.me(), **abs_args(request))
    except signin.SignedOut:
        raise signed_out() from None
    except AbsError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None
    account = row.account
    if user["id"] == account.abs_user_id:
        account.username = user["username"] or account.username
        account.abs_type = user["type"]
        account.can_download = user["can_download"]
        db.commit()
    return {"user": account_out(account, db)}


@router.post("/password")
def change_password(
    body: PasswordChange,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    account: Account = Depends(current_account),
    db: Session = Depends(get_session),
) -> dict:
    """Change your own Audiobookshelf password. Signs out your other devices."""
    problem = password_problem(body.new_password, account.username)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if body.new_password == body.current_password:
        raise HTTPException(status_code=422, detail=tr("Pick a password different from the current one."))
    start_try(request, account.username)
    try:
        others = signin.change_password(
            db, row, body.current_password, body.new_password, **abs_args(request)
        )
    except signin.SignedOut:
        forgive_try(request, account.username)
        raise signed_out() from None
    except AbsAuthError as e:
        if e.status == 400:  # the current password is wrong: that try counts
            raise HTTPException(status_code=400, detail=str(e)) from None
        forgive_try(request, account.username)
        raise signed_out() from None
    except AbsError as e:
        forgive_try(request, account.username)
        raise HTTPException(status_code=e.status if e.status == 403 else 502, detail=str(e)) from None
    try_succeeded(request, account.username)
    return {"user": account_out(account, db), "signed_out_devices": others}


@router.get("/devices")
def devices(row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)) -> dict:
    """The browsers, phones and TVs signed in to your account."""
    rows = db.scalars(
        select(SignIn).where(SignIn.account_id == row.account_id).order_by(SignIn.last_used_at.desc())
    ).all()
    return {
        "devices": [
            {
                "id": r.id,
                "name": r.device,
                "signed_in_at": r.created_at,
                "last_used_at": r.last_used_at,
                "this_device": r.id == row.id,
            }
            for r in rows
        ]
    }


@router.post("/devices/{device_id}/sign-out")
def sign_out_device(
    device_id: RowId,
    request: Request,
    response: Response,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Sign one of your devices out, in Bookend and in Audiobookshelf."""
    target = db.get(SignIn, device_id)
    if target is None or target.account_id != row.account_id:
        raise HTTPException(status_code=404, detail=tr("That device isn't signed in any more."))
    this = target.id == row.id
    request.app.state.abs_checks.pop(target.id, None)
    signin.sign_out(db, target, **abs_args(request))
    if this:
        clear_session_cookie(response, request)
    return {"ok": True, "this_device": this}


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    return header[7:].strip() or None if header[:7].lower() == "bearer " else None


def _page_passes(request: Request) -> dict[str, tuple[str, float]]:
    return request.app.state.page_passes


def safe_page(path: str) -> str:
    """``path`` if it's a page of this server, else the home page: a pass
    must never send the phone somewhere else."""
    if (
        not path.startswith("/")
        or path.startswith("//")
        or "\\" in path
        or any(ord(c) < 32 or ord(c) == 127 for c in path)
    ):
        return "/"
    parts = urlsplit(path)
    return "/" if parts.scheme or parts.netloc else path


def in_app_page(path: str) -> str:
    """``path`` marked as shown inside the phone app, so the page leaves out
    the website's own header, menu and player bar (the app has its own)."""
    parts = urlsplit(path)
    query = f"{parts.query}&in_app=1" if parts.query else "in_app=1"
    return urlunsplit(("", "", parts.path, query, parts.fragment))


@router.post("/page-pass")
def page_pass(request: Request, row: SignIn = Depends(current_sign_in)) -> dict:
    """A one-time pass for the phone apps to open Bookend's web pages (the
    reader, comics, settings, admin) signed in, without the page's own code
    ever seeing the phone's key: ``GET /api/auth/page`` swaps the pass for a
    cookie scripts can't read."""
    token = _bearer(request)
    if token is None:
        raise HTTPException(status_code=400, detail=tr("Only the phone apps need a page pass."))
    passes = _page_passes(request)
    now = time.monotonic()
    for k in [k for k, (_, until) in passes.items() if until <= now]:
        del passes[k]
    if len(passes) >= PAGE_PASS_MAX:
        raise HTTPException(
            status_code=429, detail=tr("Too many pages opening at once. Try again in a minute.")
        )
    code = secrets.token_urlsafe(32)
    passes[hash_token(code)] = (token, now + PAGE_PASS_SECONDS)
    return {"code": code, "expires_in": PAGE_PASS_SECONDS}


@router.get("/page", include_in_schema=False)
def open_page(
    request: Request,
    code: str = Query(min_length=1, max_length=128),
    next: str = Query("/", max_length=2000),
    db: Session = Depends(get_session),
) -> Response:
    """Where a phone's page pass leads: sets the sign-in cookie (one page
    scripts can't read) and goes on to the page."""
    gone = PlainTextResponse(tr("This link has run out. Go back and open the page again."), status_code=401)
    if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return gone
    entry = _page_passes(request).pop(hash_token(code), None)
    if entry is None or entry[1] <= time.monotonic():
        return gone
    token = entry[0]
    if db.scalar(select(SignIn.id).where(SignIn.token_hash == hash_token(token))) is None:
        return gone
    # The phone asks from the root of Bookend (next=/reader/1); the browser
    # needs the URL base in front.
    response = RedirectResponse(urlbase.link(in_app_page(safe_page(next))), status_code=303)
    set_session_cookie(response, request, token)
    return response
