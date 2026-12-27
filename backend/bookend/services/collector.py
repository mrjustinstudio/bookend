"""Keeps automatic collections up to date: when Audiobookshelf adds books
(Bookend hears it when automatic matching is listening, and also looks every
few minutes for a newer book), and once a day whatever happens.

Runs with the Audiobookshelf admin key from the Connections page, and the
Bindarr key for list collections."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal
from ..models import CollectionRule, Setting
from . import collections, connections, library
from .abs import AbsClient, AbsError
from .bindarr import BindarrClient, BindarrError

log = logging.getLogger(__name__)

LOOK_EVERY = 10 * 60  # seconds between looks for new books
DAILY = 24 * 3600
NEWEST = "collections.newest_added"
LAST_ALL = "collections.last_run"


def _setting(db: Session, key: str) -> int:
    row = db.get(Setting, key)
    try:
        return int(row.value) if row is not None else 0
    except ValueError:
        return 0


def _set(db: Session, key: str, value: int) -> None:
    db.merge(Setting(key=key, value=str(value)))
    db.commit()


def newest_added(abs_: AbsClient) -> int:
    """When the newest book was added, across the book libraries."""
    newest = 0
    for lib in library.libraries(abs_):
        data = (
            abs_.get(f"/api/libraries/{lib['id']}/items", limit=1, sort="addedAt", desc=1, minified=1) or {}
        )
        for item in data.get("results") or []:
            newest = max(newest, int(item.get("addedAt") or 0))
    return newest


def run_all(
    db: Session,
    *,
    abs_transport: Any = None,
    bindarr_transport: Any = None,
    only: int | None = None,
) -> dict:
    """Bring every automatic collection (or just `only`) up to date.
    {"ran": n, "problems": n}. Raises connections.NotConnected without the
    Audiobookshelf admin key."""
    rows = list(db.scalars(select(CollectionRule).order_by(CollectionRule.id)))
    if only is not None:
        rows = [r for r in rows if r.id == only]
    if not rows:
        return {"ran": 0, "problems": 0}
    key = connections.key_for(db, connections.ABS_ADMIN)
    lists: dict[int, list[dict]] = {}
    problems = 0
    with AbsClient(settings.abs_url, access_token=key, transport=abs_transport) as abs_:
        books = collections.every_book(abs_)
        for row in rows:
            try:
                wanted = None
                if row.kind == "list":
                    list_id = json.loads(row.rule or "{}").get("list_id")
                    if list_id not in lists:
                        lists[list_id] = _list_books(db, list_id, bindarr_transport)
                    wanted = lists[list_id]
                collections.run_rule(abs_, db, row, books, wanted)
            except (AbsError, BindarrError, connections.NotConnected) as e:
                problems += 1
                db.rollback()
                row.last_run, row.last_error = int(time.time()), str(e)
                db.commit()
                log.warning("Automatic collection %r didn't update: %s", row.name, e)
        if only is None:
            _set(db, NEWEST, newest_added(abs_))
            _set(db, LAST_ALL, int(time.time()))
    return {"ran": len(rows), "problems": problems}


def _list_books(db: Session, list_id: int, transport: Any) -> list[dict]:
    key = connections.key_for(db, connections.BINDARR)
    with BindarrClient(settings.bindarr_url, key, transport=transport) as bindarr:
        return bindarr.list_books(list_id)


def bindarr_lists(db: Session, transport: Any = None) -> list[dict] | None:
    """Bindarr's lists, or None when Bindarr isn't connected."""
    try:
        key = connections.key_for(db, connections.BINDARR)
    except connections.NotConnected:
        return None
    with BindarrClient(settings.bindarr_url, key, transport=transport) as bindarr:
        return bindarr.lists()


class Collector:
    """The background job (started and stopped with Bookend)."""

    def __init__(
        self,
        *,
        abs_transport: Any = None,
        bindarr_transport: Any = None,
        sessions: Callable[[], Session] = SessionLocal,
        look_every: float = LOOK_EVERY,
    ):
        self.abs_transport = abs_transport
        self.bindarr_transport = bindarr_transport
        self.sessions = sessions
        self.look_every = look_every
        self.loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._poked: asyncio.Event | None = None
        self.runs = 0

    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self._poked = asyncio.Event()
        self._task = asyncio.create_task(self._forever())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def poke(self) -> None:
        """New books: look now (safe from any thread)."""
        if self.loop is not None and self._poked is not None:
            self.loop.call_soon_threadsafe(self._poked.set)

    async def _forever(self) -> None:
        while True:
            poked = False
            try:
                await asyncio.wait_for(self._poked.wait(), timeout=self.look_every)
                poked = True
            except TimeoutError:
                pass
            self._poked.clear()
            try:
                await asyncio.to_thread(self.look, poked)
            except Exception:  # noqa: BLE001 - keep going whatever went wrong
                log.exception("Automatic collections: the look went wrong")

    def look(self, poked: bool = False) -> bool:
        """Run every automatic collection when books were added, or a day has
        passed. Whether they ran."""
        with self.sessions() as db:
            if db.scalar(select(CollectionRule.id).limit(1)) is None:
                return False
            try:
                key = connections.key_for(db, connections.ABS_ADMIN)
            except connections.NotConnected:
                return False
            due = poked or time.time() - _setting(db, LAST_ALL) >= DAILY
            if not due:
                try:
                    with AbsClient(settings.abs_url, access_token=key, transport=self.abs_transport) as abs_:
                        due = newest_added(abs_) > _setting(db, NEWEST)
                except AbsError as e:
                    log.info("Automatic collections: can't look for new books: %s", e)
                    return False
            if not due:
                return False
            try:
                result = run_all(
                    db, abs_transport=self.abs_transport, bindarr_transport=self.bindarr_transport
                )
            except (AbsError, connections.NotConnected) as e:
                log.warning("Automatic collections didn't run: %s", e)
                return False
            self.runs += 1
            log.info("Automatic collections updated: %d, %d with problems", result["ran"], result["problems"])
            return True
