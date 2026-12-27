"""Wrong-password limit for signing in, changing a password and deleting an account.

Tries are counted per address and per user name:

- an address gets ``max_per_client`` tries within ``window`` seconds, then
  waits ``lockout`` seconds;
- a user name gets ``max_per_user`` tries within the window, from any
  addresses, then waits too. Spreading guesses over many addresses doesn't
  buy more tries at one person's password.

There is no limit for everyone at once: a stranger making wrong guesses can
lock out their own address, or a user name they know, but never close
signing in for everybody.

A try is counted when it starts (``attempt``), so tries sent at the same
moment can't all slip in before the first answer. A right password
(``succeeded``) clears that address's and user name's count and wait; a try
that never reached a password check (``forgive``) is taken back.

State lives in memory (``app.state.login_throttle``); a restart forgets it.
"""

from __future__ import annotations

import time
from collections import deque
from threading import Lock

MAX_PER_CLIENT = 5
MAX_PER_USER = 10
WINDOW_SECONDS = 15 * 60
LOCKOUT_SECONDS = 15 * 60


def keys(client: str, username: str | None = None) -> list[str]:
    """The counters one try goes to: its address, and the user name if known."""
    out = [f"ip:{client}"]
    if username and username.strip():
        out.append(f"user:{username.strip().lower()}")
    return out


class LoginThrottle:
    def __init__(
        self,
        *,
        max_per_client: int = MAX_PER_CLIENT,
        max_per_user: int = MAX_PER_USER,
        window: float = WINDOW_SECONDS,
        lockout: float = LOCKOUT_SECONDS,
        clock=time.monotonic,
    ) -> None:
        self.max_per_client = max_per_client
        self.max_per_user = max_per_user
        self.window = window
        self.lockout = lockout
        self._clock = clock
        self._tries: dict[str, deque[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = Lock()

    def _limit(self, key: str) -> int:
        return self.max_per_user if key.startswith("user:") else self.max_per_client

    def _wait(self, ks: list[str], now: float) -> int:
        until = max((self._locked_until.get(k, 0.0) for k in ks), default=0.0)
        return max(0, int(until - now + 0.999))

    def _tidy(self, now: float) -> None:
        for k in list(self._tries):
            q = self._tries[k]
            while q and now - q[0] > self.window:
                q.popleft()
            if not q:
                del self._tries[k]
        for k in [k for k, t in self._locked_until.items() if t <= now]:
            del self._locked_until[k]

    def retry_after(self, client: str, username: str | None = None) -> int:
        """Seconds until this address (and user name) may try again; 0 when it may now."""
        now = self._clock()
        with self._lock:
            return self._wait(keys(client, username), now)

    def attempt(self, client: str, username: str | None = None) -> int:
        """Start a try: returns 0 and counts it, or the seconds to wait (and doesn't count it)."""
        now = self._clock()
        ks = keys(client, username)
        with self._lock:
            self._tidy(now)
            wait = self._wait(ks, now)
            if wait:
                return wait
            for k in ks:
                q = self._tries.setdefault(k, deque())
                q.append(now)
                if len(q) >= self._limit(k):
                    self._locked_until[k] = now + self.lockout
            return 0

    def forgive(self, client: str, username: str | None = None) -> None:
        """Take back a try that never got to a password check (Audiobookshelf
        was unreachable, say), and the wait it alone caused."""
        with self._lock:
            for k in keys(client, username):
                q = self._tries.get(k)
                if not q:
                    continue
                q.pop()
                if len(q) < self._limit(k):
                    self._locked_until.pop(k, None)

    def succeeded(self, client: str, username: str | None = None) -> None:
        """A right password: clear this address's and user name's count and wait."""
        with self._lock:
            for k in keys(client, username):
                self._tries.pop(k, None)
                self._locked_until.pop(k, None)
