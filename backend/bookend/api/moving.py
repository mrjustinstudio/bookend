"""Moving over from other apps (MOVING-OVER.md): BookLore and Grimmory, one
person at a time, from My account (services/booklore.py). An admin sets
BookLore's address on Users first; until then the move-over is off."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import current_sign_in, require_admin
from ..config import settings
from ..db import get_session
from ..models import Account, ImportRun, SignIn
from ..services import backups, booklore, connections
from ..services.kavita import KavitaClient
from ..words import keep, tr
from .bounds import RowId
from .common import as_this_person

log = logging.getLogger(__name__)
router = APIRouter(tags=["moving over"])

ItemId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
BookLoreId = Annotated[str, Field(pattern=r"^[0-9]{1,20}$")]
NOT_ON = keep("An admin hasn't turned this on yet: it's set up on Users, under Move over from BookLore.")


class AddressIn(BaseModel):
    address: str = Field(default="", max_length=500)


class LookIn(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=500)


class BringIn(BaseModel):
    token: str = Field(min_length=10, max_length=64)
    # For the books Bookend wasn't sure of: BookLore's id to the Bookend book the person picked.
    picked: dict[BookLoreId, ItemId] = Field(default_factory=dict, max_length=booklore.MAX_BOOKS)
    # Books the person left out.
    skip: list[BookLoreId] = Field(default_factory=list, max_length=booklore.MAX_BOOKS)


@contextmanager
def _kavita(request: Request, db: Session) -> Iterator[KavitaClient | None]:
    """Kavita, to find BookLore's comics in (None when it isn't connected:
    comics are then only looked for in Audiobookshelf)."""
    try:
        key = connections.key_for(db, connections.KAVITA)
    except connections.NotConnected:
        yield None
        return
    transport = getattr(request.app.state, "kavita_transport", None)
    with KavitaClient(settings.kavita_url, key, transport=transport) as kavita:
        yield kavita


def _problem(e: booklore.Problem) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@router.get("/move-over")
def move_over(row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)) -> dict:
    """Whether the move-over from BookLore is on, and the person's last one."""
    last = booklore.last_run(db, row.account_id)
    return {
        "booklore": {"ready": bool(booklore.address(db))},
        "last": booklore.run_out(last) if last is not None else None,
    }


@router.post("/move-over/booklore/look")
def look(
    body: LookIn, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    """Sign in to BookLore as the person, read their books and show what
    would come across. Saves nothing; the password isn't kept."""
    base = booklore.address(db)
    if not base:
        raise HTTPException(status_code=409, detail=tr(NOT_ON))
    try:
        booklore.count_look(row.account_id)
        raw = booklore.read(base, body.username, body.password)
    except booklore.Problem as e:
        raise _problem(e) from None
    try:
        with _kavita(request, db) as kavita:
            return as_this_person(
                request, db, row, lambda abs_: booklore.look(db, abs_, row.account_id, raw, kavita)
            )
    except booklore.Problem as e:
        raise _problem(e) from None


@router.post("/move-over/booklore/bring")
def bring(
    body: BringIn,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Bring over what the person chose. Bookend's database is backed up first."""
    try:
        booklore.check(row.account_id, body.token)
    except booklore.Problem as e:
        raise _problem(e) from None
    try:
        backups.before_import()
    except (OSError, ValueError):
        log.exception("The backup before a move-over failed")
        raise HTTPException(
            status_code=500, detail=tr("Bookend couldn't back up its database first, so nothing was saved.")
        ) from None

    def run(abs_):
        return booklore.bring(db, abs_, row.account_id, body.token, dict(body.picked), set(body.skip))

    try:
        made = as_this_person(request, db, row, run)
    except booklore.Problem as e:
        raise _problem(e) from None
    return booklore.run_out(made)


def _mine(db: Session, row: SignIn, run_id: int) -> ImportRun:
    run = db.get(ImportRun, run_id)
    if run is None or run.account_id != row.account_id:
        raise HTTPException(status_code=404, detail=tr("That move-over isn't there any more."))
    return run


@router.get("/move-over/runs/{run_id}/left.csv")
def left_csv(
    run_id: RowId,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> Response:
    """What didn't come across, as a CSV file to keep."""
    run = _mine(db, row, run_id)
    return Response(
        booklore.left_csv(run),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": 'attachment; filename="bookend-move-over.csv"'},
    )


@router.get("/move-over/runs/{run_id}/left.json")
def left_json(
    run_id: RowId,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> Response:
    """What didn't come across, as a JSON file to keep."""
    run = _mine(db, row, run_id)
    return Response(
        json.dumps(booklore.run_out(run), indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"content-disposition": 'attachment; filename="bookend-move-over.json"'},
    )


@router.post("/move-over/runs/{run_id}/undo")
def undo(
    run_id: RowId,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Put back what a move-over replaced."""
    _mine(db, row, run_id)
    try:
        return as_this_person(request, db, row, lambda abs_: booklore.undo(db, abs_, row.account_id, run_id))
    except booklore.Problem as e:
        raise _problem(e) from None


# --- admins: where BookLore is -------------------------------------------------------------


@router.get("/admin/move-over")
def admin_settings(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return {"booklore_address": booklore.address(db)}


@router.put("/admin/move-over")
def save_admin_settings(
    body: AddressIn, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    """BookLore's address, which turns the move-over on for everyone ("" turns it off)."""
    try:
        value = booklore.set_address(db, body.address)
    except booklore.Problem as e:
        raise _problem(e) from None
    log.info("%s %s the move-over from BookLore", admin.username, "turned on" if value else "turned off")
    return {"booklore_address": value}
