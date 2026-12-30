"""Keys Bookend keeps for reaching Audiobookshelf and Kavita on everyone's
behalf (the Connections page).

- The Audiobookshelf admin key makes, changes and removes people (the Users
  page) and deletes an account when its owner asks. It must belong to an
  Audiobookshelf admin.
- The Kavita key reads comics.
- The Bindarr key reads Bindarr's lists, for automatic collections.
- The Google Books key (optional) looks books up for their maturity rating
  (services/rating_lookups.py).
- Navidrome: its address, a user name and a password, typed by an admin, for
  music (services/navidrome.py). Bookend plays from that account for
  everyone who sees music.

Each key is checked before it's kept, and can be checked again later. Keys
are never logged and never sent to a browser or phone.

A key only ever goes to the address it was saved for. The Audiobookshelf,
Kavita and Bindarr addresses come from the server's settings
(BOOKEND_ABS_URL, BOOKEND_KAVITA_URL, BOOKEND_BINDARR_URL), so each key is
kept with the address it was checked against; if that setting changes,
Bookend sends the key nowhere and asks an admin to enter it again. Navidrome's
password is kept with its own address and account (save_navidrome). Keys saved
before Bookend kept addresses are tied to the address it has when it first
starts after the update (pin_addresses).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from ..addresses import web_address
from ..config import settings
from ..models import Connection
from ..words import keep, tr
from . import bindarr
from .abs import AbsAuthError, AbsClient, AbsError
from .kavita import KavitaError, check_key

log = logging.getLogger(__name__)

ABS_ADMIN, KAVITA, BINDARR, GOOGLE_BOOKS = "abs_admin", "kavita", "bindarr", "google_books"
NAVIDROME = "navidrome"
NAMES = {
    ABS_ADMIN: keep("Audiobookshelf admin key"),
    KAVITA: keep("Kavita key"),
    BINDARR: keep("Bindarr key"),
    GOOGLE_BOOKS: keep("Google Books key"),
    NAVIDROME: "Navidrome",
}
# What NotConnected says for each kind.
NEEDED = {
    ABS_ADMIN: keep("This needs the Audiobookshelf admin key. An admin can add it under Admin, Connections."),
    KAVITA: keep("Comics need the Kavita key. An admin can add it under Admin, Connections."),
    BINDARR: keep("This needs the Bindarr key. An admin can add it under Admin, Connections."),
    GOOGLE_BOOKS: keep("This needs the Google Books key. An admin can add it under Admin, Connections."),
    NAVIDROME: keep("Music needs Navidrome. An admin can connect it under Admin, Connections."),
}
ADMIN_TYPES = {"root", "admin"}
GOOGLE_BOOKS_URL = "https://www.googleapis.com/books"
MOVED = keep(
    "{name}: saved for another address, so Bookend won't send it to {url}. "
    "An admin can enter it again under Admin, Connections."
)


def address(kind: str) -> str:
    """Where this kind's key is sent, as the server's settings say now."""
    return (
        {
            ABS_ADMIN: settings.abs_url,
            KAVITA: settings.kavita_url,
            BINDARR: settings.bindarr_url,
            GOOGLE_BOOKS: GOOGLE_BOOKS_URL,
        }[kind]
        .strip()
        .rstrip("/")
    )


def _moved(row: Connection) -> bool:
    """Whether the key was saved for another address than the one it would
    go to now. A key saved before Bookend kept addresses has none until
    pin_addresses gives it one."""
    return row.kind != NAVIDROME and row.url is not None and row.url != address(row.kind)


class NotConnected(Exception):
    """There's no working key of this kind yet."""

    def __init__(self, kind: str):
        super().__init__(tr(NEEDED[kind]))
        if kind == NAVIDROME:
            return
        self.kind = kind


class KeyForAnotherAddress(NotConnected):
    """The key was saved for another address than the server's settings now
    give, so it isn't sent anywhere until an admin enters it again."""

    def __init__(self, kind: str):
        Exception.__init__(self, tr(MOVED, name=tr(NAMES[kind]), url=address(kind)))
        self.kind = kind


class KeyProblem(Exception):
    """A key that can't be used, with the reason in plain words."""


def check_abs_admin(key: str, transport: Any = None) -> str:
    """What the key can do, or KeyProblem."""
    try:
        with AbsClient(settings.abs_url, access_token=key, transport=transport) as abs_:
            me = abs_.me()
    except AbsAuthError:
        raise KeyProblem(tr("Audiobookshelf turned this key down. Check it was copied whole.")) from None
    except AbsError as e:
        raise KeyProblem(str(e)) from None
    if me["type"] not in ADMIN_TYPES:
        raise KeyProblem(
            tr("This key belongs to {name}, who isn't an Audiobookshelf admin.", name=me["username"])
        )
    if not me["is_active"]:
        raise KeyProblem(tr("This key belongs to {name}, whose account is turned off.", name=me["username"]))
    return tr("Works. It acts as {name} ({type}).", name=me["username"], type=me["type"])


def check_kavita(key: str, transport: Any = None) -> str:
    try:
        return check_key(settings.kavita_url, key, transport)
    except KavitaError as e:
        if e.status == 401:
            raise KeyProblem(tr("Kavita turned this key down. Check it was copied whole.")) from None
        raise KeyProblem(str(e)) from None


def check_bindarr(key: str, transport: Any = None) -> str:
    try:
        return bindarr.check_key(settings.bindarr_url, key, transport)
    except bindarr.BindarrError as e:
        if e.status == 401:
            raise KeyProblem(tr("Bindarr turned this key down. Check it was copied whole.")) from None
        raise KeyProblem(str(e)) from None


def check_google_books(key: str, transport: Any = None) -> str:
    from .rating_lookups import check_google_key  # here: rating_lookups imports this module

    return check_google_key(key, transport)


# How each kind of key is checked: fn(key, transport) -> plain words, or KeyProblem.
CHECKS: dict[str, Callable[[str, Any], str]] = {
    ABS_ADMIN: check_abs_admin,
    KAVITA: check_kavita,
    BINDARR: check_bindarr,
    GOOGLE_BOOKS: check_google_books,
}


# The setting each key's address comes from (Google Books has one fixed address).
SETTINGS = {ABS_ADMIN: "BOOKEND_ABS_URL", KAVITA: "BOOKEND_KAVITA_URL", BINDARR: "BOOKEND_BINDARR_URL"}


def _plain(key: str) -> bool:
    """Only plain letters, numbers and signs, with no spaces: what every key here is. Anything
    else couldn't be sent in a request's headers."""
    return bool(key) and all(33 <= ord(c) <= 126 for c in key)


def _check(kind: str, key: str, transport: Any) -> str:
    check = CHECKS.get(kind)
    if check is None:
        raise KeyProblem(tr("Bookend can't check the {name} yet.", name=tr(NAMES[kind])))
    if not _plain(key):
        raise KeyProblem(
            tr(
                "That doesn't look like a key: keys have only plain letters, numbers and signs, with no"
                " spaces. Copy it again."
            )
        )
    where = address(kind)
    if kind in SETTINGS and where and web_address(where) is None:
        raise KeyProblem(
            tr(
                "Bookend's {setting} setting isn't a web address (it should start with http:// or"
                " https://). Fix it, then start Bookend again.",
                setting=SETTINGS[kind],
            )
        )
    return check(key, transport)


def status(db: Session) -> dict:
    out = {}
    for kind, name in NAMES.items():
        row = db.get(Connection, kind)
        out[kind] = {
            "name": tr(name),
            "saved": row is not None,
            "saved_at": row.saved_at if row else None,
            "saved_by": row.saved_by if row else None,
            "checked_at": row.checked_at if row else None,
            "ok": bool(row and row.ok),
            "detail": row.detail if row else tr("Not added yet."),
        }
        if row is not None and _moved(row):
            out[kind]["ok"] = False
            out[kind]["detail"] = str(KeyForAnotherAddress(kind))
    out[KAVITA]["url"] = settings.kavita_url
    out[BINDARR]["url"] = settings.bindarr_url
    out[ABS_ADMIN]["url"] = settings.abs_url
    out[GOOGLE_BOOKS]["url"] = GOOGLE_BOOKS_URL
    nd = db.get(Connection, NAVIDROME)
    out[NAVIDROME]["url"] = nd.url if nd else None
    out[NAVIDROME]["username"] = nd.username if nd else None
    return out


def check_navidrome(url: str, username: str, password: str, transport: Any = None) -> str:
    from .navidrome import NavidromeError, check  # here: navidrome needs nothing of this module

    try:
        return check(url, username, password, transport)
    except ValueError as e:
        raise KeyProblem(str(e)) from None
    except NavidromeError as e:
        raise KeyProblem(str(e)) from None


def save_navidrome(
    db: Session, url: str, username: str, password: str, by: str, transport: Any = None
) -> None:
    """Keep Navidrome's address and account if Bookend can play from it;
    KeyProblem (and nothing kept) if not. A blank password keeps the saved one,
    for the same address and account only."""
    from .navidrome import clean_url

    try:
        url = clean_url(url)
    except ValueError as e:
        raise KeyProblem(str(e)) from None
    row = db.get(Connection, NAVIDROME)
    username = username.strip()
    if not password:
        # The saved password only goes to the server and account it was typed
        # for (Navidrome's sign-in token can be used again against it).
        if row is None or row.url != url or (row.username or "") != username:
            raise KeyProblem(tr("Type the Navidrome account's password."))
        password = row.key
    detail = check_navidrome(url, username, password, transport)
    now = int(time.time())
    row = row or Connection(kind=NAVIDROME)
    row.key, row.url, row.username = password, url, username
    row.saved_at, row.saved_by = now, by
    row.checked_at, row.ok, row.detail = now, True, detail
    db.merge(row)
    db.commit()
    log.info("Navidrome connected by %s at %s as %s", by, url, username)


def save(db: Session, kind: str, key: str, by: str, transport: Any = None) -> None:
    """Keep the key if it works; KeyProblem (and nothing kept) if not."""
    key = key.strip()
    detail = _check(kind, key, transport)
    now = int(time.time())
    row = db.get(Connection, kind) or Connection(kind=kind)
    row.key, row.saved_at, row.saved_by = key, now, by
    row.url = address(kind)  # the address it was just checked against
    row.checked_at, row.ok, row.detail = now, True, detail
    db.merge(row)
    db.commit()
    log.info("%s saved by %s", NAMES[kind], by)


def check_again(db: Session, kind: str, transport: Any = None) -> None:
    row = db.get(Connection, kind)
    if row is None:
        raise NotConnected(kind)
    try:
        if _moved(row):
            raise KeyProblem(str(KeyForAnotherAddress(kind)))
        if kind == NAVIDROME:
            row.detail, row.ok = check_navidrome(row.url or "", row.username or "", row.key, transport), True
        else:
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
    """The kept key, for code that uses it; NotConnected when there's none,
    KeyForAnotherAddress (a NotConnected) when it was saved for another
    address than the one it would go to now."""
    row = db.get(Connection, kind)
    if row is None:
        raise NotConnected(kind)
    if _moved(row):
        raise KeyForAnotherAddress(kind)
    return row.key


def pin_addresses(db: Session) -> None:
    """At start: give a key saved before Bookend kept addresses the address
    it has now, and mark one saved for another address as not working (the
    Connections and Status pages then say so)."""
    for row in db.query(Connection).filter(Connection.kind != NAVIDROME):
        if row.kind not in NAMES:
            continue
        if row.url is None:
            row.url = address(row.kind)
        elif _moved(row) and row.ok:
            row.ok, row.detail = False, str(KeyForAnotherAddress(row.kind))
            log.warning(
                "%s was saved for another address; it won't be sent until it's entered again", NAMES[row.kind]
            )
    db.commit()
