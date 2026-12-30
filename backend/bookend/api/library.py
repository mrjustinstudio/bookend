"""The library: libraries, home shelves, lists, search, and the book, series
and author pages. Everything is read from Audiobookshelf as the signed-in
person, so they only see what Audiobookshelf lets them see."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import current_sign_in
from ..config import settings
from ..db import get_session
from ..models import SignIn
from ..services import collections, connections, descriptions, everything, library, limits
from ..services.kavita import KavitaClient, KavitaError
from ..words import tr
from .common import as_this_person

router = APIRouter(tags=["library"])
log = logging.getLogger(__name__)

# ABS ids are UUIDs; anything else never reaches ABS's address bar.
Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
# Pictures don't change often; the address carries a version when they do.
PICTURE_CACHE = "private, max-age=86400"
COVER_KEEP = "private, max-age=31536000, immutable"


class Finished(BaseModel):
    finished: bool


@router.get("/libraries")
def get_libraries(
    request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> list[dict]:
    return as_this_person(request, db, row, library.libraries)


@router.get("/libraries/{library_id}/shelves")
def get_shelves(
    library_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> list[dict]:
    return as_this_person(request, db, row, lambda abs_: library.shelves(abs_, library_id))


@router.get("/libraries/{library_id}/items")
def get_items(
    library_id: Id,
    request: Request,
    page: int = Query(0, ge=0, le=10_000),
    limit: int = Query(48, ge=1, le=200),
    sort: str = Query("title", pattern="^(" + "|".join(library.SORTS) + ")$"),
    desc: bool = False,
    show: str = Query("all", pattern="^(" + "|".join(library.SHOWS) + ")$"),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    return as_this_person(
        request,
        db,
        row,
        lambda abs_: library.items(abs_, library_id, page=page, limit=limit, sort=sort, desc=desc, show=show),
    )


def _comics_for(request: Request, db: Session, row: SignIn) -> list[dict]:
    """Kavita's comic and magazine series for the All tab, for people who
    see comics; none when Kavita isn't connected or doesn't answer."""
    person = limits.limits_for(db, row.account)
    if not person.sees("comics"):
        return []
    try:
        key = connections.key_for(db, connections.KAVITA)
    except connections.NotConnected:
        return []
    transport = getattr(request.app.state, "kavita_transport", None)
    try:
        with KavitaClient(settings.kavita_url, key, transport=transport) as kavita:
            return person.comics(everything.comic_cards(kavita))
    except KavitaError as e:
        log.warning("All tab: Kavita didn't answer: %s", e)
        return []


@router.get("/all")
def get_all(
    request: Request,
    page: int = Query(0, ge=0, le=10_000),
    limit: int = Query(48, ge=1, le=200),
    sort: str = Query("title", pattern="^(" + "|".join(library.SORTS) + ")$"),
    desc: bool = False,
    show: str = Query("all", pattern="^(" + "|".join(library.SHOWS) + ")$"),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Every book in every library, one card per book (see services/everything.py)."""
    comics = _comics_for(request, db, row)
    cards = as_this_person(
        request,
        db,
        row,
        lambda abs_: everything.everything(
            abs_, db, row.account_id, comics=comics, sort=sort, desc=desc, show=show
        ),
    )
    return everything.page_of(cards, page, limit)


@router.get("/browse")
def browse(
    request: Request,
    field: str = Query(pattern="^(" + "|".join(collections.BROWSE_FIELDS) + ")$"),
    value: str = Query(min_length=1, max_length=300),
    sort: str | None = Query(None, pattern="^(title|author|published|added|length)$"),
    desc: bool = False,
    page: int = Query(0, ge=0, le=10_000),
    limit: int = Query(48, ge=1, le=200),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Every book with one of a book page's details (a narrator, publisher,
    genre, tag, language, year, series or author), one card per book."""
    value = value.strip()
    cards = as_this_person(
        request,
        db,
        row,
        lambda abs_: collections.browse(
            collections.Shelf(abs_, db, row.account_id), field, value, sort, desc
        ),
    )
    return {
        "field": field,
        "value": value,
        "label": tr(collections.BROWSE_FIELDS[field]),
        **everything.page_of(cards, page, limit),
    }


@router.get("/items/{item_id}/versions")
def get_versions(
    item_id: Id, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    """The copies of this book in the library (itself included) and which one
    the person picked to read or listen to."""
    return as_this_person(
        request, db, row, lambda abs_: everything.book_versions(abs_, db, row.account_id, item_id)
    )


@router.put("/items/{item_id}/version")
def choose_version(
    item_id: Id, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    """Remember this copy as the one the person reads or listens to."""
    try:
        return as_this_person(
            request, db, row, lambda abs_: everything.choose(abs_, db, row.account_id, item_id)
        )
    except LookupError:
        raise HTTPException(status_code=404, detail=tr("Not found in Audiobookshelf.")) from None


@router.get("/libraries/{library_id}/search")
def get_search(
    library_id: Id,
    request: Request,
    q: str = Query(..., min_length=1, max_length=200),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    return as_this_person(request, db, row, lambda abs_: library.search(abs_, library_id, q.strip()))


@router.get("/items/{item_id}")
def get_item(
    item_id: Id, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    # A book whose file has no real description gets one from Open Library or Audible (looked up once, then kept).
    return as_this_person(
        request, db, row, lambda abs_: descriptions.fill(abs_, db, library.item(abs_, item_id))
    )


@router.get("/items/{item_id}/related")
def get_related(
    item_id: Id, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> list[dict]:
    """Other books for the book's page: more in its series, more by its authors."""
    return as_this_person(request, db, row, lambda abs_: library.related(abs_, item_id))


@router.post("/items/{item_id}/finished")
def mark_finished(
    item_id: Id,
    body: Finished,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    progress = as_this_person(
        request, db, row, lambda abs_: library.set_finished(abs_, item_id, body.finished)
    )
    return {"progress": progress}


@router.get("/items/{item_id}/cover")
def get_cover(
    item_id: Id,
    request: Request,
    width: int | None = Query(None, ge=32, le=1600),
    v: str | None = Query(None, max_length=64),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> Response:
    params = {"width": width, "format": "webp"} if width else {}

    def run(abs_):
        limits.require_seen(abs_, item_id)  # a cover shows the book: not for one hidden from them
        return abs_.get_bytes(f"/api/items/{item_id}/cover", **params)

    content, kind = as_this_person(request, db, row, run)
    # A cover's address carries the book's version (?v=), and a new cover
    # makes a new address, so a versioned one is kept for good.
    return Response(content, media_type=kind, headers={"Cache-Control": COVER_KEEP if v else PICTURE_CACHE})


@router.get("/libraries/{library_id}/series/{series_id}")
def get_series(
    library_id: Id,
    series_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    return as_this_person(request, db, row, lambda abs_: library.series(abs_, library_id, series_id))


@router.get("/authors/{author_id}")
def get_author(
    author_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    return as_this_person(request, db, row, lambda abs_: library.author(abs_, author_id))


@router.get("/authors/{author_id}/image")
def get_author_image(
    author_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> Response:
    content, kind = as_this_person(
        request, db, row, lambda abs_: abs_.get_bytes(f"/api/authors/{author_id}/image")
    )
    return Response(content, media_type=kind, headers={"Cache-Control": PICTURE_CACHE})
