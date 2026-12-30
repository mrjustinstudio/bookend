"""Who is playing something now, for the Restart dialog ("2 people are
playing now"). Kept in memory only: a restart starts it empty.

A book or episode counts while its player saves the place (every 15 seconds
by default); a song counts from when it starts streaming. Anything not heard
of for WINDOW_SECONDS stops counting, and closing a book stops it at once.
"""

from __future__ import annotations

import threading
import time

# Long enough for a song between streams and a player that saves its place
# less often; short enough that a paused book soon drops out.
WINDOW_SECONDS = 5 * 60

_seen: dict[tuple[int, str], float] = {}
_lock = threading.Lock()


def heard(account_id: int, what: str, now: float | None = None) -> None:
    """Someone's player is playing `what` (a session id, or "music")."""
    with _lock:
        _seen[(account_id, what)] = time.time() if now is None else now


def stopped(account_id: int, what: str) -> None:
    with _lock:
        _seen.pop((account_id, what), None)


def people_now(now: float | None = None) -> int:
    """How many people played something within the last WINDOW_SECONDS."""
    now = time.time() if now is None else now
    with _lock:
        for key in [k for k, at in _seen.items() if now - at > WINDOW_SECONDS]:
            del _seen[key]
        return len({account_id for account_id, _ in _seen})


def forget_all() -> None:
    """For tests."""
    with _lock:
        _seen.clear()
