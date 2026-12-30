"""Admin > Backups: back up now, download, delete and restore
backups, the daily backup's schedule, and the new-version check."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..auth import require_admin
from ..db import get_session
from ..models import Account
from ..services import backups, collections, everything, pictures, updates
from ..words import tr

log = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", tags=["backups"])


class Schedule(BaseModel):
    daily: bool
    keep: int = Field(ge=1, le=backups.KEEP_MOST)


class RestoreYes(BaseModel):
    confirm: Literal["restore"]


class UpdateCheck(BaseModel):
    enabled: bool


def _listing(db: Session) -> dict:
    return {
        "backups": backups.list_all(),
        "settings": backups.get_settings(db),
        "keep_most": backups.KEEP_MOST,
        "warning": tr(backups.WARNING),
    }


def _missing(name: str) -> HTTPException:
    return HTTPException(status_code=404, detail=tr("There's no backup called {name}.", name=repr(name)))


@router.get("/backups")
def list_backups(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return _listing(db)


@router.post("/backups")
def back_up_now(admin: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    made = backups.make("manual")
    log.info("%s made a backup: %s", admin.username, made["name"])
    return {"made": made, **_listing(db)}


@router.put("/backups/settings")
def save_schedule(
    body: Schedule, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    backups.save_settings(db, body.daily, body.keep)
    return _listing(db)


@router.get("/backups/{name}")
def download_backup(name: str, _: Account = Depends(require_admin)) -> FileResponse:
    path = backups.path_for(name)
    if path is None:
        raise _missing(name)
    return FileResponse(path, media_type="application/zip", filename=name)


@router.delete("/backups/{name}")
def delete_backup(
    name: str, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    if not backups.delete(name):
        raise _missing(name)
    log.info("%s deleted the backup %s", admin.username, name)
    return _listing(db)


def _after_restore(request: Request) -> None:
    """Forget everything kept in memory about the old database."""
    state = request.app.state
    pictures.forget()
    everything.forget()
    collections.forget()
    state.abs_checks.clear()
    state.page_passes.clear()
    state.health.forget()
    state.matcher.wake()
    state.collector.poke()


def _restore(request: Request, path: Path, who: str) -> dict:
    try:
        done = backups.restore(path)
    except backups.BadBackup as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    _after_restore(request)
    log.warning("%s restored a backup (a fresh one was made first: %s)", who, done["before"]["name"])
    return done


@router.post("/backups/{name}/restore")
def restore_backup(
    name: str, body: RestoreYes, request: Request, admin: Account = Depends(require_admin)
) -> dict:
    path = backups.path_for(name)
    if path is None:
        raise _missing(name)
    return _restore(request, path, admin.username)


@router.post("/backups-upload/restore", max_body_size=backups.MAX_UPLOAD)
async def restore_uploaded(
    request: Request,
    confirm: Literal["restore"] = Query(description='"restore": the admin said yes'),
    admin: Account = Depends(require_admin),
) -> dict:
    """A backup file from the admin's computer (the request's body, at most
    512 MB): checked, then restored like a listed one."""
    if int(request.headers.get("content-length") or 0) > backups.MAX_UPLOAD:
        raise HTTPException(status_code=413, detail=tr("That file is bigger than a Bookend backup can be."))
    with tempfile.TemporaryDirectory(dir=backups.folder()) as tmp:
        upload = Path(tmp) / "upload.zip"
        size = 0
        # The file is written a piece at a time off the event loop, so a big
        # upload neither fills memory nor holds up other requests.
        f = await run_in_threadpool(upload.open, "wb")
        try:
            async for chunk in request.stream():
                size += len(chunk)
                if size > backups.MAX_UPLOAD:
                    raise HTTPException(
                        status_code=413, detail=tr("That file is bigger than a Bookend backup can be.")
                    )
                await run_in_threadpool(f.write, chunk)
        finally:
            await run_in_threadpool(f.close)
        if size == 0:
            raise HTTPException(status_code=422, detail=tr("Choose a backup file first."))
        return await run_in_threadpool(_restore, request, upload, admin.username)


# --- the new-version check --------------------------------------------------------


@router.get("/updates")
def get_updates(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return updates.summary(db)


@router.get("/updates/releases")
def get_releases(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return updates.releases(db)


@router.put("/updates")
def save_updates(
    body: UpdateCheck, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    updates.set_enabled(db, body.enabled)
    return updates.summary(db)


@router.post("/updates/check")
def check_updates_now(
    request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    if not updates.enabled(db):
        raise HTTPException(status_code=409, detail=tr("The check is off. Turn it on first."))
    return updates.check(db, getattr(request.app.state, "github_transport", None))
