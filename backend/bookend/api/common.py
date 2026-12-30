"""Shared bits for the API routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from .. import languages
from ..auth import client_ip
from ..models import Account, SignIn
from ..services import limits, signin
from ..services.abs import AbsClient, AbsError
from ..words import tr

T = TypeVar("T")

MIN_PASSWORD = 8
MAX_PASSWORD = 256


def account_out(a: Account, db: Session) -> dict:
    kinds = limits.kinds_for(db, a)
    ready = limits.ready_kinds(db)
    return {
        "id": a.id,
        "username": a.username,
        "abs_user_id": a.abs_user_id,
        "type": a.abs_type,
        "is_admin": a.is_admin,
        "can_download": a.can_download,
        # What they see: audiobooks, ebooks, podcasts, comics, music (each
        # turned on for them by an admin, with its server connected; podcasts
        # also need a podcast library in Audiobookshelf).
        "kinds": kinds,
        # Kept for apps older than "kinds".
        "sees_comics": "comics" in kinds,
        # The kinds whose server is connected, so the apps can tell "not set
        # up on this server" from "not turned on for you".
        "server_kinds": [k for k in limits.KINDS if k in ready],
        # The highest age rating they see ("adult": no limit).
        "max_rating": a.max_rating or "adult",
        # The language they picked (en, de, es, fr, pt-BR), or None: follow
        # the device or browser.
        "language": languages.of_account(a),
        "last_login_at": a.last_login_at.isoformat() if a.last_login_at else None,
    }


def abs_transport(request: Request):
    """The way out to Audiobookshelf: None (the network) except in tests."""
    return request.app.state.abs_transport


def abs_args(request: Request) -> dict:
    """What every call to Audiobookshelf needs: the visitor's address (ABS
    counts sign-in tries per address) and the way out to it."""
    return {"ip": client_ip(request), "transport": abs_transport(request)}


def signed_out() -> HTTPException:
    return HTTPException(status_code=401, detail=tr("Your sign-in has ended. Please sign in again."))


def abs_problem(e: AbsError) -> HTTPException:
    """An Audiobookshelf trouble as an answer the apps understand."""
    if e.status == 404:
        return HTTPException(status_code=404, detail=tr("Not found in Audiobookshelf."))
    if e.status == 403:
        return HTTPException(status_code=403, detail=tr("Audiobookshelf doesn't let you see that."))
    if e.status == 409:  # Bookend's own "can't do that with this book"
        return HTTPException(status_code=409, detail=str(e))
    return HTTPException(status_code=502, detail=str(e))


def as_this_person(request: Request, db: Session, row: SignIn, fn: Callable[[AbsClient], T]) -> T:
    """Ask Audiobookshelf something as the signed-in person, turning its
    troubles into answers the apps understand."""
    person = limits.limits_for(db, row.account)

    def as_them(abs_: AbsClient) -> T:
        abs_.limits = person
        return fn(abs_)

    try:
        return signin.call_abs(db, row, as_them, **abs_args(request))
    except signin.SignedOut:
        raise signed_out() from None
    except AbsError as e:
        raise abs_problem(e) from None


async def may_have(request: Request, db: Session, row: SignIn, item_id: str, kind: str) -> None:
    """For the routes that pass files through: stop here unless the person
    may have this item as ``kind`` (audiobooks, ebooks or podcasts). Asks
    Audiobookshelf only when some are hidden from them."""
    person = limits.limits_for(db, row.account)
    if kind not in person.kinds:
        raise limits.turned_off(kind)
    if person.checks(kind):
        await run_in_threadpool(
            as_this_person, request, db, row, lambda abs_: limits.require(abs_, item_id, kind)
        )


def password_problem(password: str, username: str | None = None) -> str | None:
    """Why ``password`` can't be a new password, or None when it's fine."""
    if len(password) < MIN_PASSWORD:
        return tr("Passwords need at least {count} characters.", count=MIN_PASSWORD)
    if len(password) > MAX_PASSWORD:
        return tr("Passwords can have at most {count} characters.", count=MAX_PASSWORD)
    if not password.strip():
        return tr("Passwords can't be only spaces.")
    if username and password.strip().lower() == username.strip().lower():
        return tr("The password can't be the same as the user name.")
    return None
