"""Health check, version, the Logs page, and Restart (admins only)."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import __version__, logbuffer
from ..auth import current_account, require_admin
from ..db import get_session
from ..models import Account
from ..services import diagnostics as diagnostics_
from ..services import listening, stopping, updates
from ..services import status as status_
from ..words import tr
from .bounds import BIGGEST
from .common import abs_transport

router = APIRouter(prefix="/system", tags=["system"])
log = logging.getLogger(__name__)

# Changes on every start, so a page waiting on a restart can tell the new
# Bookend from the old one still finishing.
STARTED = f"{os.getpid()}-{time.time():.3f}"
# Long enough for the answer to reach the browser first.
STOP_DELAY_SECONDS = 0.5


class HealthAnswer(BaseModel):
    ok: bool
    version: str


@router.get(
    "/health",
    response_model=HealthAnswer,
    responses={503: {"model": HealthAnswer, "description": "Bookend can't use its database: ok is false"}},
)
def health(request: Request) -> JSONResponse:
    """Open to everyone, for Docker and Synology health checks: ok while
    Bookend and its database work, and 503 when the database doesn't answer.
    A server Bookend connects to being off doesn't count (System > Status
    shows it): restarting Bookend wouldn't fix it."""
    ok = request.app.state.health.ok()
    return JSONResponse({"ok": ok, "version": __version__}, status_code=200 if ok else 503)


@router.get("/status")
def status(
    request: Request, account: Account = Depends(current_account), db: Session = Depends(get_session)
) -> dict:
    """Bookend's version and whether Audiobookshelf answers; for admins,
    Kavita, Bindarr and Navidrome too (when they're set up), Google Books
    and mail as saved, whether all is well, and
    what System > Status shows about the server itself."""
    if not account.is_admin:
        # Reviewed (CodeQL stack-trace-exposure): the text is str() of AbsError, BindarrError or
        # NotConnected, which only ever hold Bookend's own sentences (tr(...)), never a library's
        # exception or a trace; Audiobookshelf's own words stay in AbsError.body.
        # tests/test_security.py checks every raise of them.
        # codeql[py/stack-trace-exposure]
        return {
            "app": "Bookend",
            "version": __version__,
            "audiobookshelf": status_.audiobookshelf(abs_transport(request)),
        }
    state = request.app.state
    found = status_.checks(
        db,
        abs_transport=abs_transport(request),
        kavita_transport=getattr(state, "kavita_transport", None),
        bindarr_transport=getattr(state, "bindarr_transport", None),
        navidrome_transport=getattr(state, "navidrome_transport", None),
    )
    found["database"].update(status_.database_facts(db))
    return {
        "app": "Bookend",
        "version": __version__,
        **found,
        "server": status_.server_facts(),
        "backups": status_.backup_facts(db),
        "updates": updates.summary(db),
    }


@router.get("/diagnostics")
def diagnostics(
    request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    """System > Status's "Copy diagnostics" (STUDIO-GAPS gap 7): a plain-text
    report for a problem report, with names, addresses, keys and file paths
    left out."""
    state = request.app.state
    transports = {
        "abs": abs_transport(request),
        "kavita": getattr(state, "kavita_transport", None),
        "bindarr": getattr(state, "bindarr_transport", None),
        "navidrome": getattr(state, "navidrome_transport", None),
    }
    return {"text": diagnostics_.report(db, transports=transports)}


@router.get("/logs")
def get_logs(
    _: Account = Depends(require_admin),
    level: str | None = Query(None, description="Minimum level: DEBUG, INFO, WARNING, ERROR"),
    q: str | None = Query(None, max_length=200, description="Text to look for"),
    before_id: int | None = Query(None, ge=1, le=BIGGEST, description="Only lines older than this id"),
    limit: int = Query(200, ge=1, le=1000),
) -> dict:
    if level and not logbuffer.level_number(level):
        raise HTTPException(status_code=400, detail=tr("Unknown level {level}", level=repr(level)))
    entries = logbuffer.buffer.query(level=level, q=q, before_id=before_id, limit=limit)
    return {
        "entries": entries,
        "has_more": len(entries) == limit,
        "kept": len(logbuffer.buffer),
        "capacity": logbuffer.MAX_RECORDS,
        "counts": logbuffer.buffer.counts(),
        "files_on": logbuffer.log_dir() is not None,
    }


@router.delete("/logs")
def clear_logs(_: Account = Depends(require_admin)) -> dict:
    """Empty the on-screen list. Log files are kept."""
    return {"cleared": logbuffer.buffer.clear()}


@router.get("/logs/files")
def get_log_files(_: Account = Depends(require_admin)) -> dict:
    d = logbuffer.log_dir()
    return {"folder": str(d) if d else None, "files": logbuffer.list_files()}


@router.get("/logs/files/{name}")
def download_log_file(name: str, _: Account = Depends(require_admin)) -> FileResponse:
    p = logbuffer.file_path(name)
    if p is None:
        raise HTTPException(status_code=404, detail=tr("No such log file"))
    # Reviewed (CodeQL path-injection): logbuffer.file_path only gives a path for a log file's
    # own name in the log folder (FILE_NAME_RE), and None for anything else.
    # codeql[py/path-injection]
    return FileResponse(p, media_type="text/plain; charset=utf-8", filename=name)


# ---- Restart and Shut down (the account menu, DESIGN-RULES B1.4) ----------
#
# Both stop Bookend the way `docker stop` does: it takes no new requests, the
# ones under way finish (up to 8 seconds, see main.run), then the daily
# chores and the matcher stop after the write they're on. Restart then starts
# it again in the same process (services/stopping.py); Shut down leaves it
# stopped.


def in_container() -> bool:
    """True in Docker or Podman, where Shut down would only start Bookend
    again (restart: unless-stopped), so the menu offers Restart only."""
    return (
        Path("/.dockerenv").exists()
        or Path("/run/.containerenv").exists()
        or bool(os.environ.get("container"))
    )


async def _stop_soon(again: bool) -> None:
    await asyncio.sleep(STOP_DELAY_SECONDS)
    stopping.ask(again)


# The task, kept so it isn't dropped before it runs.
_stopping: set[asyncio.Task] = set()


def schedule_stop(again: bool) -> None:
    """Tests put a stand-in here, so the test run isn't stopped."""
    task = asyncio.get_running_loop().create_task(_stop_soon(again))
    _stopping.add(task)
    task.add_done_callback(_stopping.discard)


def _stop(account: Account, what: str, again: bool) -> None:
    # Logs is Bookend's list of what happened.
    log.warning("%s asked Bookend to %s", account.username, what)
    schedule_stop(again)


@router.get("/lifecycle")
def lifecycle(_: Account = Depends(require_admin)) -> dict:
    """What the account menu offers admins: Restart, and Shut down where
    Bookend doesn't run in a container; how many people are playing
    something now; and this start's stamp, which changes when Bookend has
    started again."""
    docker = in_container()
    return {
        "in_container": docker,
        "can_restart": stopping.can_restart(),
        "can_shut_down": not docker,
        "playing_now": listening.people_now(),
        "started": STARTED,
    }


@router.post("/restart")
async def restart(account: Account = Depends(require_admin)) -> dict:
    """Stop Bookend and start it again. The answer comes first."""
    _stop(account, "restart", True)
    return {"stopping": True, "started": STARTED}


@router.post("/shutdown")
async def shut_down(account: Account = Depends(require_admin)) -> dict:
    """Stop Bookend. In a container it starts again, so the menu offers
    only Restart there."""
    _stop(account, "shut down", False)
    return {"stopping": True, "started": STARTED}
