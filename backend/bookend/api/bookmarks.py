"""Bookmarks with notes: in audiobooks (kept by Audiobookshelf, so they sync
with its apps) and in ebooks (kept by Bookend). See services/bookmarks.py."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from ..auth import current_sign_in
from ..db import get_session
from ..models import SignIn
from ..services import bookmarks
from ..words import tr
from .bounds import RowId
from .common import as_this_person

router = APIRouter(tags=["bookmarks"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Seconds = Annotated[float, Field(ge=0, le=10_000_000)]
# Audiobookshelf needs some words for each bookmark.
AudioNote = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=bookmarks.MAX_NOTE)
]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=bookmarks.MAX_NOTE)]


class AudioBookmark(BaseModel):
    time: Seconds  # seconds into the book
    note: AudioNote


class NewEbookBookmark(BaseModel):
    location: str = Field(min_length=1, max_length=4000)  # the reader's place marker (an EPUB CFI)
    fraction: float = Field(ge=0, le=1)  # how far through the book
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""  # the chapter
    note: Note = ""


class EbookNote(BaseModel):
    note: Note


def _gone() -> HTTPException:
    return HTTPException(status_code=404, detail=tr("That bookmark is gone."))


# --- audiobooks --------------------------------------------------------------------


@router.get("/items/{item_id}/bookmarks/audio")
def audio_bookmarks(
    item_id: Id, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    return {"bookmarks": as_this_person(request, db, row, lambda abs_: bookmarks.audio(abs_, item_id))}


@router.post("/items/{item_id}/bookmarks/audio")
def add_audio_bookmark(
    item_id: Id,
    body: AudioBookmark,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    seconds = round(body.time, 2)
    found = as_this_person(
        request, db, row, lambda abs_: bookmarks.add_audio(abs_, item_id, seconds, body.note)
    )
    return {"bookmarks": found}


@router.put("/items/{item_id}/bookmarks/audio")
def change_audio_bookmark(
    item_id: Id,
    body: AudioBookmark,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    found = as_this_person(
        request, db, row, lambda abs_: bookmarks.change_audio(abs_, item_id, body.time, body.note)
    )
    return {"bookmarks": found}


@router.delete("/items/{item_id}/bookmarks/audio")
def remove_audio_bookmark(
    item_id: Id,
    request: Request,
    time: Seconds = Query(description="The bookmark's time, as the list gave it"),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    return {
        "bookmarks": as_this_person(
            request, db, row, lambda abs_: bookmarks.remove_audio(abs_, item_id, time)
        )
    }


# --- ebooks ------------------------------------------------------------------------


@router.get("/items/{item_id}/bookmarks/ebook")
def ebook_bookmarks(
    item_id: Id, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    return {"bookmarks": bookmarks.ebook(db, row.account_id, item_id)}


@router.post("/items/{item_id}/bookmarks/ebook")
def add_ebook_bookmark(
    item_id: Id,
    body: NewEbookBookmark,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    try:
        found = bookmarks.add_ebook(
            db, row.account_id, item_id, body.location, body.fraction, body.label, body.note
        )
    except bookmarks.TooMany:
        raise HTTPException(
            status_code=409,
            detail=tr("A book can have at most {count} bookmarks.", count=bookmarks.MAX_PER_BOOK),
        ) from None
    return {"bookmarks": found}


@router.put("/items/{item_id}/bookmarks/ebook/{bookmark_id}")
def change_ebook_bookmark(
    item_id: Id,
    bookmark_id: RowId,
    body: EbookNote,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    found = bookmarks.change_ebook(db, row.account_id, item_id, bookmark_id, body.note)
    if found is None:
        raise _gone()
    return {"bookmarks": found}


@router.delete("/items/{item_id}/bookmarks/ebook/{bookmark_id}")
def remove_ebook_bookmark(
    item_id: Id,
    bookmark_id: RowId,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    found = bookmarks.remove_ebook(db, row.account_id, item_id, bookmark_id)
    if found is None:
        raise _gone()
    return {"bookmarks": found}
