"""The Matching page's server side (admins only): what automatic matching
has done and is doing, its switches, "Needs a look", History with Undo, and
"Match now" for one book.

An admin's buttons run as that admin in Audiobookshelf, like Find chapters,
so ABS records the change as theirs. The background queue runs as the
Audiobookshelf admin key on the Connections page."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import current_sign_in, require_admin
from ..config import settings
from ..db import get_session
from ..models import Account, SignIn
from ..services import connections, matching
from ..services.abs import AbsClient, AbsError
from ..words import keep, tr
from .bounds import RowId
from .common import abs_problem, abs_transport, as_this_person

log = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/matching", tags=["admin"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
AsinText = Annotated[str, Field(pattern=r"^\s*[A-Za-z0-9]{10}\s*$")]


class Switches(BaseModel):
    auto: bool | None = None
    chapters: bool | None = None
    threshold: int | None = Field(None, ge=matching.LOWEST, le=matching.HIGHEST)


class Pick(BaseModel):
    asin: AsinText


def _problem(e: matching.MatchProblem) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


def _overview(request: Request, db: Session) -> dict:
    return {
        **matching.summary(db),
        "settings": matching.get_settings(db),
        "status": request.app.state.matcher.status(),
    }


def _as_admin(request: Request, db: Session, row: SignIn, fn):
    try:
        return as_this_person(request, db, row, fn)
    except matching.MatchProblem as e:
        raise _problem(e) from None


@router.get("")
def overview(
    request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    return _overview(request, db)


@router.put("/settings")
def change_settings(
    body: Switches,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    matching.put_settings(
        db, by=admin.username, auto=body.auto, chapters_on=body.chapters, threshold=body.threshold
    )
    request.app.state.matcher.wake()
    return _overview(request, db)


@router.post("/retry")
def try_again(
    request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    """Connect again, and stop waiting for Audible."""
    request.app.state.matcher.wake()
    return _overview(request, db)


@router.post("/run")
def match_everything(
    request: Request, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    """Put every audiobook still missing an ASIN or chapters in the queue,
    the ones waiting for a look too (skipped ones stay skipped)."""
    matcher = request.app.state.matcher
    if not matcher.running:
        raise HTTPException(status_code=409, detail=tr("Matching isn't running. Restart Bookend."))
    try:
        key = connections.key_for(db, connections.ABS_ADMIN)
    except connections.NotConnected:
        raise HTTPException(
            status_code=409,
            detail=tr(
                "Matching works in the background as the Audiobookshelf admin key. Add it "
                "under Admin, Connections, first."
            ),
        ) from None
    try:
        with AbsClient(settings.abs_url, access_token=key, transport=abs_transport(request)) as abs_:
            ids, _ = matching.backlog(abs_, db, again=True)
    except AbsError as e:
        raise abs_problem(e) from None
    matcher.add(ids, keep("Match everything now"))
    log.info("%s asked to match everything: %d books", admin.username, len(ids))
    return {**_overview(request, db), "queued": len(ids)}


@router.post("/books/{item_id}")
def match_now(
    item_id: Id,
    request: Request,
    admin: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Match now: match this book and add its chapters, whatever the
    switches say, even when it was skipped."""
    return _as_admin(
        request,
        db,
        row,
        lambda abs_: matching.process(
            db, abs_, item_id, by=admin.username, ignore_switches=True, ignore_skip=True
        ),
    )


@router.get("/books/{item_id}/search")
def search_again(
    item_id: Id,
    request: Request,
    title: str = Query(..., min_length=1, max_length=300),
    author: str = Query("", max_length=200),
    _: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Audible's results for other words, scored against the book. Saves
    nothing."""

    def look(abs_):
        book = matching.facts(abs_.get(f"/api/items/{item_id}", expanded=1) or {})
        results = matching.search(abs_, book, title=title, author=author)
        return {"results": [matching.shown_result(r) for r in results[:10]]}

    return _as_admin(request, db, row, look)


@router.post("/books/{item_id}/use")
def use_this(
    item_id: Id,
    body: Pick,
    request: Request,
    admin: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    return _as_admin(
        request, db, row, lambda abs_: matching.use(db, abs_, item_id, body.asin, by=admin.username)
    )


@router.post("/books/{item_id}/skip")
def none_of_these(
    item_id: Id, request: Request, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    try:
        matching.skip(db, item_id, by=admin.username)
    except matching.MatchProblem as e:
        raise _problem(e) from None
    return _overview(request, db)


@router.delete("/books/{item_id}/skip")
def look_again(
    item_id: Id, request: Request, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    try:
        matching.look_again(db, item_id, by=admin.username)
    except matching.MatchProblem as e:
        raise _problem(e) from None
    return _overview(request, db)


@router.post("/changes/{change_id}/undo")
def undo(
    change_id: RowId,
    request: Request,
    admin: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    done = _as_admin(request, db, row, lambda abs_: matching.undo(db, abs_, change_id, by=admin.username))
    return {**_overview(request, db), **done}
