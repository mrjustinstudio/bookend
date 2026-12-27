"""Shared bits for the API routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from ..auth import client_ip
from ..models import Account, SignIn
from ..services import signin
from ..services.abs import AbsClient, AbsError

T = TypeVar("T")

MIN_PASSWORD = 8
MAX_PASSWORD = 256


def account_out(a: Account) -> dict:
    return {
        "id": a.id,
        "username": a.username,
        "abs_user_id": a.abs_user_id,
        "type": a.abs_type,
        "is_admin": a.is_admin,
        "can_download": a.can_download,
        "sees_comics": a.sees_comics,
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
    return HTTPException(status_code=401, detail="Your sign-in has ended. Please sign in again.")


def abs_problem(e: AbsError) -> HTTPException:
    """An Audiobookshelf trouble as an answer the apps understand."""
    if e.status == 404:
        return HTTPException(status_code=404, detail="Not found in Audiobookshelf.")
    if e.status == 403:
        return HTTPException(status_code=403, detail="Audiobookshelf doesn't let you see that.")
    if e.status == 409:  # Bookend's own "can't do that with this book"
        return HTTPException(status_code=409, detail=str(e))
    return HTTPException(status_code=502, detail=str(e))


def as_this_person(request: Request, db: Session, row: SignIn, fn: Callable[[AbsClient], T]) -> T:
    """Ask Audiobookshelf something as the signed-in person, turning its
    troubles into answers the apps understand."""
    try:
        return signin.call_abs(db, row, fn, **abs_args(request))
    except signin.SignedOut:
        raise signed_out() from None
    except AbsError as e:
        raise abs_problem(e) from None


def password_problem(password: str, username: str | None = None) -> str | None:
    """Why ``password`` can't be a new password, or None when it's fine."""
    if len(password) < MIN_PASSWORD:
        return f"Passwords need at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return f"Passwords can have at most {MAX_PASSWORD} characters."
    if not password.strip():
        return "Passwords can't be only spaces."
    if username and password.strip().lower() == username.strip().lower():
        return "The password can't be the same as the user name."
    return None
