"""How people sign in to Bookend.

Everyone signs in with their Audiobookshelf user name and password (the
approved design, Dec 10 2026). This module is the only place that knows
that: the API routes call ``sign_in``, ``call_abs``, ``open_stream``, ``sign_out`` and
``change_password``. Switching to Bookend's own profiles later would mean
changing this file and ``Account``, not the routes or the web app.

Each signed-in device gets its own Audiobookshelf keys, kept on the server.
The short-lived access key is renewed with the refresh key when it is about
to run out, or when ABS turns it down. If ABS turns down the refresh key
too (password changed, user removed, 30 days unused), the device is signed
out of Bookend.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections.abc import Callable
from typing import TypeVar

import httpx
from sqlalchemy import delete, select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..auth import hash_token
from ..config import settings
from ..models import ABS_ADMIN_TYPES, Account, SignIn, utcnow
from ..words import keep, tr
from .abs import AbsAuthError, AbsClient, AbsLogin, AbsStream

log = logging.getLogger(__name__)

T = TypeVar("T")
# Renew the access key when it has less than this many seconds left.
REFRESH_MARGIN = 120

_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


class SignedOut(Exception):
    """This device's Audiobookshelf sign-in has ended; sign in again."""


FIRST_RUN = keep(
    "Bookend isn't set up yet: an Audiobookshelf admin needs to sign in first. "
    "Everyone else can sign in after that."
)


class NotSetUpError(Exception):
    """Nobody has signed in to this Bookend yet, and this person isn't an admin."""


def first_run(db: Session) -> bool:
    """True until the first person signs in. Only an Audiobookshelf admin (or
    root) may be first, so whoever runs the server sets Bookend up (Connections)
    before anyone else uses it. Once anyone has signed in it never applies again."""
    return db.scalar(select(Account.id).limit(1)) is None


def _lock_for(sign_in_id: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(sign_in_id, threading.Lock())


def _client(*, ip: str | None, transport, access_token: str | None = None) -> AbsClient:
    return AbsClient(settings.abs_url, access_token=access_token, client_ip=ip, transport=transport)


def _store_keys(row: SignIn, login: AbsLogin) -> None:
    row.abs_access_token = login.access_token
    row.abs_refresh_token = login.refresh_token
    row.access_expires_at = login.access_expires_at


def _update_account(db: Session, user: dict) -> Account:
    account = db.scalar(select(Account).where(Account.abs_user_id == user["id"]))
    if account is None:
        account = Account(abs_user_id=user["id"], username=user["username"])
        db.add(account)
    account.username = user["username"] or account.username
    account.abs_type = user["type"]
    account.can_download = user["can_download"]
    return account


def sign_in(
    db: Session,
    username: str,
    password: str,
    *,
    ip: str,
    device: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[SignIn, str]:
    """Check the user name and password with Audiobookshelf and start a
    signed-in device. Returns the device row and its new Bookend key.
    Raises AbsAuthError for a wrong password, AbsBusyError, AbsError, or
    NotSetUpError for someone other than an admin before anyone has signed in."""
    with _client(ip=ip, transport=transport) as abs_:
        login = abs_.login(username, password)
    if not login.user["id"] or not login.user["is_active"]:
        raise AbsAuthError(tr("Audiobookshelf turned down the sign-in."), 401)
    if login.user["type"] not in ABS_ADMIN_TYPES and first_run(db):
        raise NotSetUpError(tr(FIRST_RUN))
    account = _update_account(db, login.user)
    account.last_login_at = utcnow()
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    row = SignIn(
        account=account,
        token_hash=hash_token(token),
        device=(device or "").strip()[:128] or None,
        created_at=now,
        last_used_at=now,
        last_ip=ip,
    )
    _store_keys(row, login)
    db.add(row)
    db.commit()
    log.info("%s signed in from %s", account.username, ip)
    return row, token


def _end(db: Session, row: SignIn) -> None:
    log.info("Audiobookshelf ended a sign-in of %s; they need to sign in again", row.account.username)
    db.delete(row)
    db.commit()


def end_sign_in(db: Session, row: SignIn) -> None:
    """Sign this device out of Bookend because Audiobookshelf turned its person off."""
    _end(db, row)


def ensure_fresh(
    db: Session,
    row: SignIn,
    *,
    ip: str | None,
    transport: httpx.BaseTransport | None = None,
    force: bool = False,
) -> None:
    """Renew this device's access key if it's about to run out (or always,
    with ``force``). Raises SignedOut when Audiobookshelf won't renew it."""
    if not force and row.access_expires_at - time.time() > REFRESH_MARGIN:
        return
    with _lock_for(row.id):
        stale_key = row.abs_access_token
        try:
            db.refresh(row)
        except InvalidRequestError:  # signed out meanwhile
            raise SignedOut() from None
        # Another request may have renewed it while we waited.
        if row.abs_access_token != stale_key or (
            not force and row.access_expires_at - time.time() > REFRESH_MARGIN
        ):
            return
        try:
            with _client(ip=ip, transport=transport) as abs_:
                login = abs_.refresh(row.abs_refresh_token)
        except AbsAuthError:
            _end(db, row)
            raise SignedOut() from None
        _store_keys(row, login)
        if login.user["id"] == row.account.abs_user_id:
            _update_account(db, login.user)
        db.commit()


def call_abs(
    db: Session,
    row: SignIn,
    fn: Callable[[AbsClient], T],
    *,
    ip: str | None,
    transport: httpx.BaseTransport | None = None,
) -> T:
    """Run ``fn`` with an Audiobookshelf client signed in as this device's
    person. If ABS turns the access key down, renew it once and try again."""
    for attempt in (0, 1):
        ensure_fresh(db, row, ip=ip, transport=transport, force=attempt == 1)
        with _client(ip=ip, transport=transport, access_token=row.abs_access_token) as abs_:
            try:
                return fn(abs_)
            except AbsAuthError:
                if attempt == 1:
                    _end(db, row)
                    raise SignedOut() from None
    raise AssertionError("unreachable")


async def open_stream(
    db: Session,
    row: SignIn,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    ip: str | None,
    transport=None,
) -> AbsStream:
    """Open a file in Audiobookshelf as this device's person, to pass through
    piece by piece. Like ``call_abs``, a turned-down key is renewed once."""
    for attempt in (0, 1):
        await run_in_threadpool(ensure_fresh, db, row, ip=ip, transport=transport, force=attempt == 1)
        stream = await AbsStream.open(
            settings.abs_url,
            path,
            access_token=row.abs_access_token,
            client_ip=ip,
            headers=headers,
            transport=transport,
        )
        if stream.status != 401:
            return stream
        await stream.aclose()
    await run_in_threadpool(_end, db, row)
    raise SignedOut()


def sign_out(
    db: Session, row: SignIn, *, ip: str | None, transport: httpx.BaseTransport | None = None
) -> None:
    """End this device's sign-in, in Bookend and in Audiobookshelf."""
    refresh_token = row.abs_refresh_token
    db.delete(row)
    db.commit()
    try:
        with _client(ip=ip, transport=transport) as abs_:
            abs_.logout(refresh_token)
    except Exception as e:  # the Bookend side is already done
        log.warning("Couldn't tell Audiobookshelf about a sign-out: %s", e)


def change_password(
    db: Session,
    row: SignIn,
    current: str,
    new: str,
    *,
    ip: str | None,
    transport: httpx.BaseTransport | None = None,
) -> int:
    """Change the person's Audiobookshelf password. Their other devices are
    signed out; this one stays signed in. Returns how many were signed out.
    Raises AbsAuthError when the current password is wrong."""
    ensure_fresh(db, row, ip=ip, transport=transport)
    with _client(ip=ip, transport=transport, access_token=row.abs_access_token) as abs_:
        new_keys = abs_.change_password(current, new, row.abs_refresh_token)
    if new_keys is None:
        # ABS ended every sign-in, this one too: sign in again with the new password.
        with _client(ip=ip, transport=transport) as abs_:
            new_keys = abs_.login(row.account.username, new)
    _store_keys(row, new_keys)
    others = db.execute(
        delete(SignIn).where(SignIn.account_id == row.account_id, SignIn.id != row.id)
    ).rowcount
    db.commit()
    log.info("%s changed their password; %d other device(s) signed out", row.account.username, others)
    return others or 0
