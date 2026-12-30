"""Bookend's chores, run in the background while it's up: the daily backup
(services/backups.py) and the new-version check (services/updates.py), each
looking once an hour whether a day has passed since it last ran, so a server
that was off overnight catches up soon after it starts; and, every hour,
asking outside sources about titles' age ratings (services/rating_lookups.py)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from ..db import SessionLocal
from . import backups, rating_lookups, updates

log = logging.getLogger(__name__)

FIRST_WAIT = 120.0  # after Bookend starts, so starting stays quick
EVERY = 3600.0
RATINGS_EVERY = 3600.0  # asking outside sources about age ratings


class Chores:
    def __init__(
        self,
        github_transport: Any = None,
        first_wait: float = FIRST_WAIT,
        every: float = EVERY,
        abs_transport: Any = None,
        kavita_transport: Any = None,
        ratings: bool = True,
    ):
        self.github_transport = github_transport
        self.abs_transport = abs_transport
        self.kavita_transport = kavita_transport
        self.ratings = ratings
        self._ratings_at = 0.0
        self.first_wait = first_wait
        self.every = every
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._forever())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def run_due(self, now: float | None = None) -> dict:
        """Whatever is due now; what ran."""
        done: dict = {}
        with SessionLocal() as db:
            try:
                made = backups.run_daily(db, now)
                if made:
                    done["backup"] = made["name"]
            except Exception:  # noqa: BLE001 - a failed backup must not stop the update check
                log.exception("The daily backup went wrong")
                done["backup_failed"] = True
            try:
                if updates.run_daily(db, self.github_transport, now):
                    done["update_check"] = True
            except Exception:  # noqa: BLE001
                log.exception("The new-version check went wrong")
            at = time.time() if now is None else now
            if self.ratings and at - self._ratings_at >= RATINGS_EVERY:
                self._ratings_at = at
                try:
                    found = rating_lookups.run(
                        db, abs_transport=self.abs_transport, kavita_transport=self.kavita_transport
                    )
                    if found.get("asked") or found.get("comics_rated"):
                        done["ratings"] = found
                except Exception:  # noqa: BLE001
                    log.exception("Looking up age ratings went wrong")
        return done

    async def _forever(self) -> None:
        await asyncio.sleep(self.first_wait)
        while True:
            try:
                await asyncio.to_thread(self.run_due)
            except Exception:  # noqa: BLE001 - keep going whatever went wrong
                log.exception("Daily chores went wrong")
            await asyncio.sleep(self.every)
