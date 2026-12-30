"""Automatic matching in the background (the work itself is in matching.py).

Nothing runs on a timer. Bookend keeps one live connection open to
Audiobookshelf (ABS) as the admin key from the Connections page, and:

- when ABS says books were added (``item_added`` from its folder watcher,
  ``items_added`` from a scan), each new audiobook goes in the queue;
- each time the connection opens (when Bookend starts, and after a drop)
  it asks ABS once for books added since the newest one it saw, because
  ABS doesn't send events again for a connection that wasn't there;
- the first time, it looks through every book already in the library
  instead (the one-time backfill);
- an admin can put every unfinished book in the queue (Match everything now).

The queue works on one book at a time with a short pause between books, so
a big import doesn't flood Audible. When Audible doesn't answer, the queue
waits (5 minutes, then longer, up to an hour) and tries the same book again.
With both switches off there's no connection at all.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Callable, Iterable
from typing import Any

from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal
from ..words import keep, tr
from . import abs_socket, connections, matching
from .abs import AbsAuthError, AbsClient, AbsError

log = logging.getLogger(__name__)

# Seconds between books.
PAUSE = 3.0
# Seconds before connecting again after a drop, growing each time.
RECONNECT = (5, 15, 60, 300)
# Seconds to wait when Audible doesn't answer, growing each time.
AUDIBLE_WAIT = (300, 900, 1800, 3600)


def _in_words(seconds: float) -> str:
    if seconds < 60:
        return f"{int(seconds)} seconds"
    minutes = round(seconds / 60)
    return "a minute" if minutes == 1 else f"{minutes} minutes"


class Matcher:
    def __init__(
        self,
        *,
        abs_transport: Any = None,
        connect: abs_socket.Connect | None = None,
        pause: float = PAUSE,
        sessions: Callable[[], Session] = SessionLocal,
        on_new_books: Callable[[], None] | None = None,
    ):
        self.abs_transport = abs_transport
        # Told when Audiobookshelf adds books (automatic collections look then).
        self.on_new_books = on_new_books
        self.connect = connect or abs_socket.connect
        self.pause = pause
        self.sessions = sessions
        self.loop: asyncio.AbstractEventLoop | None = None
        self._tasks: set[asyncio.Task] = set()
        self._queue: deque[tuple[str, bool]] = deque()
        self._queued: set[str] = set()
        self._switches: dict = {}
        self._reconnects = 0
        self._backfilling = False
        self.connection = {"state": "stopped", "detail": keep("Matching isn't running."), "since": None}
        self.run = {"label": None, "done": 0, "total": 0, "current": None}
        self.audible: dict | None = None

    # --- starting and stopping (Bookend's startup and shutdown) -------------------

    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self._work = asyncio.Event()
        self._wake = asyncio.Event()
        self._retry = asyncio.Event()
        self._spawn(self._listen_forever())
        self._spawn(self._work_forever())

    async def stop(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.loop = None

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("Matching stopped working: %r", task.exception())

    # --- for the API (called from its threads) ------------------------------------

    @property
    def running(self) -> bool:
        return self.loop is not None

    def wake(self) -> None:
        """The switches or the admin key changed, or an admin pressed Try
        again: look at everything afresh."""
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._on_wake)

    def add(self, ids: list[str], label: str) -> None:
        """Put books in the queue (Match everything now)."""
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._enqueue, ids, label, True)

    def status(self) -> dict:
        """What the Matching page shows. The words are kept in English (they
        go to the log too) and put into the reader's language here."""
        connection, run = dict(self.connection), dict(self.run)
        connection["detail"] = tr(connection["detail"]) if connection["detail"] else connection["detail"]
        run["label"] = tr(run["label"]) if run["label"] else run["label"]
        audible = dict(self.audible) if self.audible else None
        if audible and audible.get("reason"):
            audible["reason"] = tr(audible["reason"])
        return {"connection": connection, "run": run, "waiting": len(self._queue), "audible": audible}

    def _on_wake(self) -> None:
        self._wake.set()
        self._retry.set()

    # --- the live connection --------------------------------------------------------

    def _set(self, state: str, detail: str) -> None:
        if (state, detail) != (self.connection["state"], self.connection["detail"]):
            log.info("Matching: %s", detail)
            self.connection = {"state": state, "detail": detail, "since": int(time.time())}

    def _ready(self) -> tuple[str | None, str, str]:
        """The admin key to listen with, or why not: (key, state, words).
        Raises AbsError when ABS can't be reached."""
        with self.sessions() as db:
            self._switches = matching.get_settings(db)
            if not (self._switches["auto"] or self._switches["chapters"]):
                return (
                    None,
                    "off",
                    keep("Automatic matching is off. Turn a switch on to listen for new books."),
                )
            try:
                key = connections.key_for(db, connections.ABS_ADMIN)
            except connections.NotConnected:
                return (
                    None,
                    "off",
                    keep(
                        "Add the Audiobookshelf admin key (under Admin, Connections) to listen for new books."
                    ),
                )
        try:
            with AbsClient(settings.abs_url, access_token=key, transport=self.abs_transport) as abs_:
                me = abs_.me()
        except AbsAuthError:
            return (
                None,
                "problem",
                keep("Audiobookshelf turned the admin key down. Check it under Admin, Connections."),
            )
        if not me["can_update"]:
            return (
                None,
                "problem",
                (
                    f"Audiobookshelf won't let {me['username']} change books. In Audiobookshelf, turn on "
                    "“Can Update” for them (Settings, then Users), then press Try again."
                ),
            )
        return key, "connecting", keep("Connecting to Audiobookshelf…")

    async def _sleep(self, event: asyncio.Event, seconds: float) -> None:
        try:
            await asyncio.wait_for(event.wait(), seconds)
        except TimeoutError:
            pass

    async def _listen_forever(self) -> None:
        while True:
            self._wake.clear()
            try:
                key, state, words = await asyncio.to_thread(self._ready)
            except AbsError as e:
                key, state, words = None, "retry", str(e)
            if key is None and state != "retry":
                self._set(state, words)
                await self._wake.wait()
                continue
            reason = words
            if key is not None:
                self._set(state, words)
                try:
                    await abs_socket.listen(
                        self.connect,
                        abs_socket.socket_url(settings.abs_url),
                        key,
                        on_ready=self._on_ready,
                        on_event=self._on_event,
                        stop=self._wake,
                    )
                    if self._wake.is_set():
                        continue  # asked to look again
                    reason = "Audiobookshelf ended the live connection."
                except abs_socket.SignInRefused:
                    self._set(
                        "problem",
                        keep("Audiobookshelf turned the admin key down. Check it under Admin, Connections."),
                    )
                    await self._wake.wait()
                    continue
                except abs_socket.SocketProblem as e:
                    reason = str(e)
                except Exception as e:  # noqa: BLE001 - any network trouble means connect again later
                    log.info("Live connection to Audiobookshelf dropped: %r", e)
                    reason = "Can't reach Audiobookshelf's live connection."
            wait = RECONNECT[min(self._reconnects, len(RECONNECT) - 1)]
            self._reconnects += 1
            self._set("problem", f"Not connected: {reason} Trying again in {_in_words(wait)}.")
            await self._sleep(self._wake, wait)

    def _on_ready(self) -> None:
        self._reconnects = 0
        self._set("listening", keep("Listening for new books."))
        self._spawn(self._catch_up())

    def _on_event(self, name: str, data: Any) -> None:
        if name == "item_added":
            items: Iterable = [data]
        elif name == "items_added":
            items = data if isinstance(data, list) else []
        else:
            return
        ids: list[str] = []
        newest = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            book = matching.facts(item)
            newest = max(newest, book["added_at"])
            if matching.needs_work(book, self._switches):
                ids.append(book["id"])
        if newest:
            self._spawn(asyncio.to_thread(self._remember, newest))
            if self.on_new_books is not None:
                self.on_new_books()
        if ids:
            log.info("Audiobookshelf added %d audiobook(s) to match", len(ids))
            self._enqueue(ids, keep("New books"))

    # --- catching up ------------------------------------------------------------------

    def _remember(self, newest: int) -> None:
        with self.sessions() as db:
            if newest > int(matching.setting(db, matching.LAST_ADDED, "0") or 0):
                matching.set_setting(db, matching.LAST_ADDED, newest)

    def _missed(self) -> tuple[list[str], bool]:
        """Books to look at now the connection is open: every unfinished
        one the first time (the backfill), else those added since."""
        with self.sessions() as db:
            key = connections.key_for(db, connections.ABS_ADMIN)
            first = matching.setting(db, matching.BACKFILL) != "done"
            since = int(matching.setting(db, matching.LAST_ADDED, "0") or 0)
            with AbsClient(settings.abs_url, access_token=key, transport=self.abs_transport) as abs_:
                if first:
                    ids, newest = matching.backlog(abs_, db)
                else:
                    ids, newest = matching.added_since(abs_, db, since)
        self._remember(newest)
        return ids, first

    async def _catch_up(self) -> None:
        try:
            ids, first = await asyncio.to_thread(self._missed)
        except Exception as e:  # noqa: BLE001 - the next connection tries again
            log.warning("Matching couldn't look for missed books: %s", e)
            return
        if first:
            log.info("Matching: looking through the library once (%d books to look at)", len(ids))
            self._backfilling = True
            self._enqueue(ids, keep("Looking through the library"))
            if not ids:
                await self._backfill_done()
        elif ids:
            log.info("Matching: %d book(s) added while Bookend wasn't listening", len(ids))
            self._enqueue(ids, keep("Books added while Bookend wasn't listening"))

    async def _backfill_done(self) -> None:
        self._backfilling = False

        def save() -> None:
            with self.sessions() as db:
                matching.set_setting(db, matching.BACKFILL, "done")

        await asyncio.to_thread(save)
        log.info("Matching: finished looking through the library")

    # --- the queue ----------------------------------------------------------------------

    def _enqueue(self, ids: list[str], label: str, ignore_switches: bool = False) -> None:
        added = 0
        for item_id in ids:
            if item_id in self._queued:
                continue
            self._queue.append((item_id, ignore_switches))
            self._queued.add(item_id)
            added += 1
        if not added:
            return
        if self.run["done"] >= self.run["total"]:
            self.run = {"label": label, "done": 0, "total": added, "current": None}
        else:
            self.run = {**self.run, "total": self.run["total"] + added}
        self._work.set()

    def _drop_queue(self) -> None:
        self._queue.clear()
        self._queued.clear()
        self._backfilling = False
        self.run = {"label": None, "done": 0, "total": 0, "current": None}

    def _process(self, item_id: str, ignore_switches: bool) -> dict:
        with self.sessions() as db:
            key = connections.key_for(db, connections.ABS_ADMIN)
            with AbsClient(settings.abs_url, access_token=key, transport=self.abs_transport) as abs_:
                return matching.process(db, abs_, item_id, ignore_switches=ignore_switches)

    async def _work_forever(self) -> None:
        waits = 0
        while True:
            await self._work.wait()
            while self._queue:
                item_id, ignore_switches = self._queue[0]
                self.run = {**self.run, "current": item_id}
                try:
                    await asyncio.to_thread(self._process, item_id, ignore_switches)
                except matching.AudibleDown as e:
                    wait = AUDIBLE_WAIT[min(waits, len(AUDIBLE_WAIT) - 1)]
                    waits += 1
                    self.audible = {"reason": str(e), "until": int(time.time() + wait)}
                    log.warning("Matching waits %s: %s", _in_words(wait), e)
                    self._retry.clear()
                    await self._sleep(self._retry, wait)
                    self.audible = None
                    continue  # the same book again
                except (matching.NotAllowed, AbsAuthError, connections.NotConnected) as e:
                    words = (
                        "Audiobookshelf turned the admin key down. Check it under Admin, Connections."
                        if isinstance(e, AbsAuthError)
                        else str(e)
                    )
                    self._set("problem", f"{words} Matching stopped.")
                    self._drop_queue()
                    break
                except Exception as e:  # noqa: BLE001 - one book's trouble mustn't stop the queue
                    log.warning("Matching %s didn't work: %s", item_id, e)
                waits = 0
                if self._queue and self._queue[0][0] == item_id:
                    self._queue.popleft()
                    self._queued.discard(item_id)
                self.run = {**self.run, "done": self.run["done"] + 1, "current": None}
                if self._queue and self.pause:
                    await asyncio.sleep(self.pause)
            self._work.clear()
            self.run = {**self.run, "current": None}
            if self._backfilling and not self._queue:
                await self._backfill_done()
