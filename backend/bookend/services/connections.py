"""Keys Bookend keeps for reaching Audiobookshelf and Kavita on everyone's
behalf (the Connections page).

- The Audiobookshelf admin key makes, changes and removes people (the Users
  page) and deletes an account when its owner asks. It must belong to an
  Audiobookshelf admin.
- The Kavita key reads comics.
- The Bindarr key reads Bindarr's lists, for automatic collections.

Each key is checked before it's kept, and can be checked again later. Keys
are never logged and never sent to a browser or phone.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from ..config import settings
from ..models import Connection
from . import bindarr
from .abs import AbsAuthError, AbsClient, AbsError
from .kavita import KavitaError, check_key

log = logging.getLogger(__name__)

ABS_ADMIN, KAVITA, BINDARR = "abs_admin", "kavita", "bindarr"
NAMES = {ABS_ADMIN: "Audiobookshelf admin key", KAVITA: "Kavita key", BINDARR: "Bindarr key"}
ADMIN_TYPES = {"root", "admin"}


class NotConnected(Exception):
    """There's no working key of this kind yet."""

    def __init__(self, kind: str):
        what = "Comics need" if kind == KAVITA else "This needs"
        super().__init__(f"{what} the {NAMES[kind]}. An admin can add it in Settings, under Connections.")
        self.kind = kind


class KeyProblem(Exception):
    """A key that can't be used, with the reason in plain words."""


def check_abs_admin(key: str, transport: Any = None) -> str:
    """What the key can do, or KeyProblem."""
    try:
        with AbsClient(settings.abs_url, access_token=key, transport=transport) as abs_:
            me = abs_.me()
    except AbsAuthError:
        raise KeyProblem("Audiobookshelf turned this key down. Check it was copied whole.") from None
    except AbsError as e:
        raise KeyProblem(str(e)) from None
    if me["type"] not in ADMIN_TYPES:
        raise KeyProblem(f"This key belongs to {me['username']}, who isn't an Audiobookshelf admin.")
    if not me["is_active"]:
        raise KeyProblem(f"This key belongs to {me['username']}, whose account is turned off.")
    return f"Works. It acts as {me['username']} ({me['type']})."


def check_kavita(key: str, transport: Any = None) -> str:
    try:
        return check_key(settings.kavita_url, key, transport)
    except KavitaError as e:
        if e.status == 401:
            raise KeyProblem("Kavita turned this key down. Check it was copied whole.") from None
        raise KeyProblem(str(e)) from None


def check_bindarr(key: str, transport: Any = None) -> str:
    try:
        return bindarr.check_key(settings.bindarr_url, key, transport)
    except bindarr.BindarrError as e:
        if e.status == 401:
            raise KeyProblem("Bindarr turned this key down. Check it was copied whole.") from None
        raise KeyProblem(str(e)) from None


# How each kind of key is checked: fn(key, transport) -> plain words, or KeyProblem.
CHECKS: dict[str, Callable[[str, Any], str]] = {
    ABS_ADMIN: check_abs_admin,
    KAVITA: check_kavita,
    BINDARR: check_bindarr,
}


def _check(kind: str, key: str, transport: Any) -> str:
    check = CHECKS.get(kind)
    if check is None:
        raise KeyProblem(f"Bookend can't check the {NAMES[kind]} yet.")
    return check(key, transport)


def status(db: Session) -> dict:
    out = {}
    for kind, name in NAMES.items():
        row = db.get(Connection, kind)
        out[kind] = {
            "name": name,
            "saved": row is not None,
            "saved_at": row.saved_at if row else None,
            "saved_by": row.saved_by if row else None,
            "checked_at": row.checked_at if row else None,
            "ok": bool(row and row.ok),
            "detail": row.detail if row else "Not added yet.",
        }
    out[KAVITA]["url"] = settings.kavita_url
    out[BINDARR]["url"] = settings.bindarr_url
    out[ABS_ADMIN]["url"] = settings.abs_url
    return out


def save(db: Session, kind: str, key: str, by: str, transport: Any = None) -> None:
    """Keep the key if it works; KeyProblem (and nothing kept) if not."""
    key = key.strip()
    detail = _check(kind, key, transport)
    now = int(time.time())
    row = db.get(Connection, kind) or Connection(kind=kind)
    row.key, row.saved_at, row.saved_by = key, now, by
    row.checked_at, row.ok, row.detail = now, True, detail
    db.merge(row)
    db.commit()
    log.info("%s saved by %s", NAMES[kind], by)


def check_again(db: Session, kind: str, transport: Any = None) -> None:
    row = db.get(Connection, kind)
    if row is None:
        raise NotConnected(kind)
    try:
        row.detail, row.ok = _check(kind, row.key, transport), True
    except KeyProblem as e:
        row.detail, row.ok = str(e), False
        log.warning("%s no longer works: %s", NAMES[kind], e)
    row.checked_at = int(time.time())
    db.commit()


def remove(db: Session, kind: str, by: str) -> None:
    row = db.get(Connection, kind)
    if row is not None:
        db.delete(row)
        db.commit()
        log.info("%s removed by %s", NAMES[kind], by)


def key_for(db: Session, kind: str) -> str:
    """The kept key, for code that uses it; NotConnected when there's none."""
    row = db.get(Connection, kind)
    if row is None:
        raise NotConnected(kind)
    return row.key
