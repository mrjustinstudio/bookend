"""Finding chapters for audiobooks that have none (admins only).

Looking (and searching Audible for a book's ASIN) is free; only
``POST /admin/chapters/{id}`` changes the book in Audiobookshelf, and it
runs as the signed-in admin."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import current_sign_in, require_admin
from ..db import get_session
from ..models import Account, SignIn
from ..services import chapters, matching
from .common import as_this_person

router = APIRouter(prefix="/admin/chapters", tags=["admin"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Region = Literal["us", "ca", "uk", "au", "fr", "de", "jp", "it", "in", "es"]
AsinText = Annotated[str, Field(pattern=r"^\s*[A-Za-z0-9]{10}\s*$")]
CoverName = Annotated[str, Path(pattern=r"^" + chapters.COVER_NAME + r"$")]


class SaveChapters(BaseModel):
    asin: AsinText
    region: Region = "us"
    no_intro: bool = False
    # How many chapters the preview showed; a different count means Audible's
    # list changed in between, and nothing is saved.
    count: int = Field(ge=1, le=2000)
    # Save the ASIN on the book in Audiobookshelf too (only when ticked).
    keep_asin: bool = False


def _problem(e: chapters.ChapterProblem) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@router.get("/missing")
def books_without_chapters(
    request: Request,
    _: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    return as_this_person(request, db, row, chapters.missing)


@router.get("/covers/{name}")
def audible_cover(name: CoverName, request: Request, _: Account = Depends(require_admin)) -> Response:
    """An Audible cover picture for the matches list, passed through Bookend."""
    try:
        body, kind = chapters.audible_cover(name, request.app.state.web_transport)
    except chapters.ChapterProblem as e:
        raise _problem(e) from None
    return Response(body, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{item_id}/matches")
def find_on_audible(
    item_id: Id,
    request: Request,
    region: Region = "us",
    title: str | None = Query(None, max_length=300),
    author: str | None = Query(None, max_length=200),
    _: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """The book on Audible, by title and author, closest in length first to
    pick. Saves nothing."""
    try:
        return as_this_person(
            request, db, row, lambda abs_: chapters.matches(abs_, item_id, region, title, author)
        )
    except chapters.ChapterProblem as e:
        raise _problem(e) from None


@router.get("/{item_id}")
def look(
    item_id: Id,
    request: Request,
    asin: str | None = Query(None, max_length=20),
    region: Region = "us",
    _: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """The book now, and Audible's chapters fitted to it. Saves nothing."""
    try:
        return as_this_person(request, db, row, lambda abs_: chapters.preview(abs_, item_id, asin, region))
    except chapters.ChapterProblem as e:
        raise _problem(e) from None


@router.post("/{item_id}")
def save(
    item_id: Id,
    body: SaveChapters,
    request: Request,
    admin: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    try:
        saved = as_this_person(
            request,
            db,
            row,
            lambda abs_: chapters.save(
                abs_,
                item_id,
                asin=chapters.clean_asin(body.asin),
                region=body.region,
                no_intro=body.no_intro,
                expect=body.count,
                by=admin.username,
                keep_asin=body.keep_asin,
            ),
        )
    except chapters.ChapterProblem as e:
        raise _problem(e) from None
    # A "Needs a look" on the Matching page about this book is settled.
    matching.chapters_saved(db, item_id, asin_saved=bool(saved.get("asin_saved")))
    return saved
