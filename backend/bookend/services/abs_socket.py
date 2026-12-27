"""Audiobookshelf's live connection: the one its own web page uses to hear
about new books as they're added.

ABS 2.38 runs Socket.IO 4, which speaks Engine.IO 4 over a WebSocket. This
is just enough of that for Bookend, so no Socket.IO package is needed:

    ABS:     0{"sid":…,"pingInterval":25000,"pingTimeout":20000}   (open)
    Bookend: 40                                                 (join)
    ABS:     40{"sid":…}
    Bookend: 42["auth","<key>"]                                 (ABS's sign-in)
    ABS:     42["init",{…}]  or  42["auth_failed",{"message":…}]
    ABS:     2  (ping), answered with 3 (pong)
    ABS:     42["item_added",{…}]  /  42["items_added",[…]]

ABS signs a live connection in with the same keys as its API (an API key
from its API Keys page works), and sends each event only to connections
whose user may see the book. The key goes only to ABS, on the home network.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Protocol
from urllib.parse import urlsplit, urlunsplit

log = logging.getLogger(__name__)

# Waiting longer than this to open the connection is giving up.
OPEN_TIMEOUT = 15.0
# A batch of 10 books with their files can be large.
MAX_MESSAGE = 32 * 1024 * 1024


class SocketProblem(Exception):
    """The live connection didn't work, in plain words."""


class SignInRefused(SocketProblem):
    """ABS turned the key down."""


class Connection(Protocol):
    async def send(self, message: str) -> None: ...
    async def recv(self) -> str | bytes: ...
    async def close(self) -> None: ...


Connect = Callable[[str], Awaitable[Connection]]


def socket_url(abs_url: str) -> str:
    """Where ABS's live connection is, from where ABS is."""
    parts = urlsplit(abs_url)
    scheme = "wss" if parts.scheme == "https" else "ws"
    path = parts.path.rstrip("/") + "/socket.io/"
    return urlunsplit((scheme, parts.netloc, path, "EIO=4&transport=websocket", ""))


async def connect(url: str) -> Connection:
    """A WebSocket to ABS, with the websockets package (uvicorn's)."""
    try:
        from websockets.asyncio.client import connect as open_websocket
    except ImportError:  # pragma: no cover - it ships with uvicorn[standard]
        raise SocketProblem("Bookend is missing its websockets package.") from None
    return await open_websocket(
        url,
        open_timeout=OPEN_TIMEOUT,
        close_timeout=5,
        # Engine.IO sends its own pings.
        ping_interval=None,
        max_size=MAX_MESSAGE,
        user_agent_header="Bookend",
    )


async def _next(conn: Connection, stop: asyncio.Event, quiet: float) -> str | None:
    """The next message, or None when ``stop`` is set first."""
    receive = asyncio.ensure_future(conn.recv())
    halt = asyncio.ensure_future(stop.wait())
    try:
        done, _ = await asyncio.wait({receive, halt}, timeout=quiet, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (receive, halt):
            if not task.done():
                task.cancel()
    if receive in done:
        message = receive.result()
        return message.decode("utf-8", "replace") if isinstance(message, bytes) else message
    if halt in done:
        return None
    raise SocketProblem("Audiobookshelf's live connection went quiet.")


def _event(message: str) -> tuple[str, Any] | None:
    """A Socket.IO event ("42" then an optional ack number, then a JSON
    list) as its name and first argument."""
    body = message[2:].lstrip("0123456789")
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, list) or not data or not isinstance(data[0], str):
        return None
    return data[0], data[1] if len(data) > 1 else None


async def listen(
    connect_: Connect,
    url: str,
    key: str,
    *,
    on_ready: Callable[[], None],
    on_event: Callable[[str, Any], None],
    stop: asyncio.Event,
) -> None:
    """Open the live connection, sign in with ``key``, and hand each event
    to ``on_event`` until ``stop`` is set (then return). ``on_ready`` runs
    once ABS has accepted the key. A connection that drops or goes quiet
    raises SocketProblem; a key ABS turns down raises SignInRefused."""
    try:
        conn = await asyncio.wait_for(connect_(url), OPEN_TIMEOUT + 5)
    except TimeoutError:
        raise SocketProblem("Audiobookshelf didn't answer.") from None
    try:
        opened = await _next(conn, stop, OPEN_TIMEOUT)
        if opened is None:
            return
        if not opened.startswith("0"):
            raise SocketProblem("Audiobookshelf's live connection answered in a way Bookend doesn't know.")
        try:
            info = json.loads(opened[1:] or "{}")
        except ValueError:
            info = {}
        # ABS pings every pingInterval; nothing for longer than this means
        # the connection is gone.
        quiet = (
            float(info.get("pingInterval") or 25000) + float(info.get("pingTimeout") or 20000)
        ) / 1000 + 5
        await conn.send("40")
        while True:
            message = await _next(conn, stop, quiet)
            if message is None:
                return
            if message == "2":
                await conn.send("3")
            elif message.startswith("40"):
                await conn.send("42" + json.dumps(["auth", key]))
            elif message.startswith("44"):
                raise SocketProblem("Audiobookshelf turned the live connection down.")
            elif message == "1" or message.startswith("41"):
                raise SocketProblem("Audiobookshelf closed the live connection.")
            elif message.startswith("42"):
                event = _event(message)
                if event is None:
                    continue
                name, data = event
                if name == "init":
                    on_ready()
                elif name == "auth_failed":
                    raise SignInRefused("Audiobookshelf turned the admin key down.")
                else:
                    on_event(name, data)
    finally:
        try:
            await conn.close()
        except Exception as e:  # noqa: BLE001 - closing a broken connection may fail; nothing to do
            log.debug("Closing the live connection: %s", e)
