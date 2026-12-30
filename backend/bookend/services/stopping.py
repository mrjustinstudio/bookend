"""Restart and Shut down, from the account menu (api/system.py).

Bookend asks its own web server to stop, the same stop as `docker stop`: no
new requests, the ones under way get up to 8 seconds (main.run), then the
daily chores and the matcher stop after the write they're on. For Restart,
main.run then starts Bookend again in the same process (the same process id,
so its container keeps running), whether or not Docker or anything else
would have started it again.
"""

from __future__ import annotations

import os
import signal

_server = None  # the web server main.run is serving with
_again = False


def attach(server) -> None:
    """main.run's web server (a uvicorn.Server), which Restart stops."""
    global _server, _again
    _server = server
    _again = False


def can_restart() -> bool:
    """Only when main.run started Bookend: started some other way (say
    `uvicorn bookend.main:app` while working on it), nothing would start it
    again."""
    return _server is not None


def ask(again: bool) -> None:
    """Stop the web server; ``again`` starts Bookend again afterwards."""
    global _again
    _again = _again or again
    if _server is not None:
        _server.should_exit = True
    else:
        # Started some other way: stopped as Ctrl+C or `docker stop` would.
        send_stop()


def send_stop() -> None:
    os.kill(os.getpid(), signal.SIGTERM)


def start_again() -> bool:
    return _again


def forget() -> None:
    """For tests."""
    global _server, _again
    _server = None
    _again = False
