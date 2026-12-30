"""Linking a TV with a short code (see services/tv_link.py).

- ``POST /api/auth/tv/start`` (the TV): a short code to show, and a secret one.
- ``POST /api/auth/tv/poll`` (the TV): "waiting", or its own key once linked.
- ``POST /api/auth/tv/link`` (someone signed in): the short code and their
  password. Wrong codes and wrong passwords count toward the same limit as
  signing in.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import client_ip, current_account, hash_token, mark_checked
from ..db import get_session
from ..models import Account, SignIn
from ..services import signin, tv_link
from ..services.abs import AbsAuthError, AbsBusyError, AbsError
from ..words import keep, tr
from .auth import forgive_try, start_try, try_succeeded
from .common import abs_args, account_out

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth/tv", tags=["auth"])

RAN_OUT = keep("That code isn't right, or it has run out. Check the code the TV shows now.")


class TvStart(BaseModel):
    device: str | None = Field(default=None, max_length=128)


class TvPoll(BaseModel):
    secret: str = Field(min_length=1, max_length=128)


class TvLink(BaseModel):
    code: str = Field(max_length=32)
    password: str = Field(max_length=256)


def _links(request: Request) -> tv_link.TvLinks:
    return request.app.state.tv_links


def _sign_out_token(request: Request, db: Session, token: str) -> None:
    row = db.scalar(select(SignIn).where(SignIn.token_hash == hash_token(token)))
    if row is not None:
        signin.sign_out(db, row, **abs_args(request))


def _end_lost_links(request: Request, db: Session) -> None:
    """Sign out TVs that were linked but never came back for their key."""
    for token in _links(request).uncollected():
        _sign_out_token(request, db, token)


@router.post("/start")
def start(body: TvStart, request: Request, db: Session = Depends(get_session)) -> dict:
    _end_lost_links(request, db)
    try:
        secret, code = _links(request).start(body.device, client_ip(request))
    except tv_link.TooMany as e:
        raise HTTPException(status_code=429, detail=str(e)) from None
    return {
        "secret": secret,
        "code": tv_link.show_code(code),
        "expires_in": tv_link.LINK_SECONDS,
        "interval": tv_link.POLL_SECONDS,
    }


@router.post("/poll")
def poll(body: TvPoll, request: Request, db: Session = Depends(get_session)) -> dict:
    _end_lost_links(request, db)
    state, token = _links(request).collect(body.secret)
    if state == "waiting":
        return {"state": "waiting"}
    gone = HTTPException(status_code=410, detail=tr("This code has run out. The TV will show a new one."))
    if state == "gone" or token is None:
        raise gone
    row = db.scalar(select(SignIn).where(SignIn.token_hash == hash_token(token)))
    if row is None:  # signed out from the website before the TV came for it
        raise gone
    mark_checked(request, row)
    return {"state": "linked", "token": token, "user": account_out(row.account, db)}


@router.post("/link")
def link(
    body: TvLink,
    request: Request,
    account: Account = Depends(current_account),
    db: Session = Depends(get_session),
) -> dict:
    """Sign the TV showing this code in as the person linking it, after their password."""
    _end_lost_links(request, db)
    if not tv_link.tidy_code(body.code):
        raise HTTPException(status_code=422, detail=tr("Type the code the TV shows."))
    if not body.password:
        raise HTTPException(status_code=422, detail=tr("Type your password too."))
    start_try(request, account.username)
    waiting = _links(request).find(body.code)
    if waiting is None:
        raise HTTPException(status_code=404, detail=tr(RAN_OUT))
    try:
        row, token = signin.sign_in(
            db, account.username, body.password, device=waiting.device, **abs_args(request)
        )
    except AbsAuthError:
        # 400, not 401: the person linking stays signed in.
        raise HTTPException(status_code=400, detail=tr("That password isn't right.")) from None
    except AbsBusyError as e:
        forgive_try(request, account.username)
        raise HTTPException(status_code=429, detail=str(e)) from None
    except AbsError as e:
        forgive_try(request, account.username)
        raise HTTPException(status_code=502, detail=str(e)) from None
    try_succeeded(request, account.username)
    if row.account_id != account.id:
        # Audiobookshelf knows that name as someone else now: don't link them.
        signin.sign_out(db, row, **abs_args(request))
        raise HTTPException(status_code=409, detail=tr("Sign out and in again, then link the TV."))
    if not _links(request).link(body.code, token, account.username):
        signin.sign_out(db, row, **abs_args(request))
        raise HTTPException(status_code=404, detail=tr(RAN_OUT))
    log.info("%s linked a TV (%s) from %s", account.username, waiting.device, client_ip(request))
    return {"device": waiting.device}
