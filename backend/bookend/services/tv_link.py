"""Linking a TV to someone's account with a short code.

Typing a password with a TV remote is slow, so a TV signs in like this:

1. The TV asks for a code (``start``). It gets two: a short one to show on
   screen, and a long secret one it keeps to itself.
2. Someone signed in on a phone or computer opens "Link a TV" and types the
   short code with their password (``find`` and then ``link``). That signs
   the TV in to Audiobookshelf as them, with keys of its own, the same as
   any phone.
3. The TV keeps asking with its secret code (``collect``) and gets its own
   Bookend key once, when the link is done.

A code lasts ``LINK_SECONDS`` and works once. Codes live in memory: a
restart forgets them, and the TV simply asks for a new one.

Short codes use letters and digits that can't be mistaken for each other
(no 0/O, 1/I/L) and no vowels, so they never spell words.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from dataclasses import dataclass
from threading import Lock

from ..words import tr

ALPHABET = "BCDFGHJKMNPQRSTVWXZ23456789"
CODE_LENGTH = 8
LINK_SECONDS = 600
# How often the TV should ask whether it's linked yet (seconds).
POLL_SECONDS = 5
# Waiting codes at once: in all, and from one address.
MAX_WAITING = 200
MAX_WAITING_PER_ADDRESS = 5
DEVICE_NAME_MAX = 64


class TooMany(Exception):
    """Too many TVs are waiting for a code right now."""


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def tidy_code(code: str) -> str:
    """A short code as typed (any case, with spaces or a dash) the way it's kept."""
    return re.sub(r"[^0-9A-Za-z]", "", code or "").upper()


def show_code(code: str) -> str:
    """``BCDF2345`` as ``BCDF-2345``, the way the TV shows it."""
    return f"{code[:4]}-{code[4:]}"


def tidy_device(name: str | None) -> str:
    cleaned = "".join(c for c in (name or "") if c.isprintable()).strip()
    return cleaned[:DEVICE_NAME_MAX] or "TV"


@dataclass
class Waiting:
    code: str
    device: str
    address: str
    started_at: int  # seconds since 1970, for "asked 2 minutes ago"
    until: float  # on the clock
    # Set by ``link``: the TV's new Bookend key, until the TV collects it.
    token: str | None = None
    linked_by: str | None = None


class TvLinks:
    def __init__(self, *, clock=time.monotonic, wall=time.time) -> None:
        self._clock = clock
        self._wall = wall
        self._lock = Lock()
        # Keyed by the hash of the TV's secret code.
        self._waiting: dict[str, Waiting] = {}
        # Short code -> the hash of its secret code.
        self._codes: dict[str, str] = {}
        # Keys made for TVs that never came back for them (see ``uncollected``).
        self._lost: list[str] = []

    def _tidy(self, now: float) -> None:
        for key in [k for k, w in self._waiting.items() if w.until <= now]:
            w = self._waiting.pop(key)
            self._codes.pop(w.code, None)
            if w.token:
                self._lost.append(w.token)

    def _new_code(self) -> str:
        while True:
            code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
            if code not in self._codes:
                return code

    def start(self, device: str | None, address: str) -> tuple[str, str]:
        """A new pair of codes for a TV: (its secret code, the short code to show)."""
        now = self._clock()
        with self._lock:
            self._tidy(now)
            if len(self._waiting) >= MAX_WAITING:
                raise TooMany(tr("Too many TVs are linking right now. Try again in a few minutes."))
            if sum(1 for w in self._waiting.values() if w.address == address) >= MAX_WAITING_PER_ADDRESS:
                raise TooMany(tr("This TV has asked for too many codes. Try again in a few minutes."))
            secret = secrets.token_urlsafe(32)
            code = self._new_code()
            key = _hash(secret)
            self._waiting[key] = Waiting(
                code=code,
                device=tidy_device(device),
                address=address,
                started_at=int(self._wall()),
                until=now + LINK_SECONDS,
            )
            self._codes[code] = key
            return secret, code

    def find(self, code: str) -> Waiting | None:
        """The TV waiting with this short code, if it's still waiting."""
        now = self._clock()
        with self._lock:
            self._tidy(now)
            key = self._codes.get(tidy_code(code))
            w = self._waiting.get(key) if key else None
            return w if w and w.token is None else None

    def link(self, code: str, token: str, username: str) -> bool:
        """Hand the TV with this short code its new key. False when the code
        ran out (or was used) meanwhile; the key is then the caller's to end."""
        now = self._clock()
        with self._lock:
            self._tidy(now)
            key = self._codes.pop(tidy_code(code), None)
            w = self._waiting.get(key) if key else None
            if w is None or w.token is not None:
                return False
            w.token = token
            w.linked_by = username
            # The TV asks every few seconds: a minute is plenty to collect it.
            w.until = min(w.until, now + 60)
            return True

    def collect(self, secret: str) -> tuple[str, str | None]:
        """What the TV with this secret code gets: ("waiting", None),
        ("linked", its key) once, or ("gone", None) when the code ran out."""
        now = self._clock()
        with self._lock:
            self._tidy(now)
            key = _hash(secret or "")
            w = self._waiting.get(key)
            if w is None:
                return "gone", None
            if w.token is None:
                return "waiting", None
            del self._waiting[key]
            return "linked", w.token

    def uncollected(self) -> list[str]:
        """Keys made for TVs whose link ran out before they came for them.
        The caller signs those out; each is given once."""
        now = self._clock()
        with self._lock:
            self._tidy(now)
            lost, self._lost = self._lost, []
            return lost
