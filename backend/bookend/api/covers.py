"""Fixing a book: cover search (for everyone: admins fix covers, and anyone
can later pick their own), and for admins, setting the cover and the
details in Audiobookshelf, so every app sees the fix."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..auth import current_sign_in, require_admin
from ..db import get_session
from ..models import Account, SignIn
from ..services import covers, everything, limits
from ..words import tr
from .common import as_this_person
from .library import PICTURE_CACHE

router = APIRouter(tags=["covers"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Token = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
Name = Annotated[str, Field(min_length=1, max_length=200)]
Word = Annotated[str, Field(min_length=1, max_length=100)]


class NewCover(BaseModel):
    # A picture the cover search found (its token), or an address an admin pasted.
    found: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    link: str | None = Field(None, max_length=2000, pattern=r"^https?://")

    @model_validator(mode="after")
    def one_of(self):
        if bool(self.found) == bool(self.link):
            raise ValueError(tr("Send either a found picture or a link."))
        return self


class SeriesRef(BaseModel):
    name: Name
    sequence: str | None = Field(None, max_length=20)


class Details(BaseModel):
    """A book's details as an admin corrects them; a field left out stays as it is."""

    title: str | None = Field(None, min_length=1, max_length=500)
    subtitle: str | None = Field(None, max_length=500)
    authors: list[Name] | None = Field(None, max_length=20)
    narrators: list[Name] | None = Field(None, max_length=20)
    series: list[SeriesRef] | None = Field(None, max_length=10)
    description: str | None = Field(None, max_length=20000)
    publisher: str | None = Field(None, max_length=200)
    published_year: str | None = Field(None, pattern=r"^(\d{4})?$")
    isbn: str | None = Field(None, max_length=20)
    language: str | None = Field(None, max_length=50)
    genres: list[Word] | None = Field(None, max_length=30)
    tags: list[Word] | None = Field(None, max_length=30)


def _picture_problem(e: covers.PictureError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@router.get("/items/{item_id}/covers")
def find_covers(
    item_id: Id,
    request: Request,
    provider: str = Query("best", pattern="^(" + "|".join(covers.PROVIDERS) + ")$"),
    title: str | None = Query(None, max_length=300),
    author: str | None = Query(None, max_length=300),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Cover pictures for this book (its own title and author unless others are given)."""

    def run(abs_):
        limits.require_seen(abs_, item_id)  # its title and author are in the answer
        if title:
            t, a = title, author or ""
        else:
            md = ((abs_.get(f"/api/items/{item_id}") or {}).get("media") or {}).get("metadata") or {}
            t = md.get("title") or ""
            a = (
                author
                or md.get("authorName")
                or ", ".join(x.get("name", "") for x in md.get("authors") or [])
            )
        return {"title": t, "author": a, "results": covers.search(abs_, t, a, provider) if t else []}

    return as_this_person(request, db, row, run)


@router.get("/covers/found/{token}")
def show_found(token: Token, request: Request, _: SignIn = Depends(current_sign_in)) -> Response:
    url = covers.found_url(token)
    if url is None:
        raise HTTPException(status_code=404, detail=tr("That picture is gone. Search again."))
    try:
        content, kind = covers.fetch(url, transport=getattr(request.app.state, "picture_transport", None))
    except covers.PictureError as e:
        raise _picture_problem(e) from None
    return Response(content, media_type=kind, headers={"Cache-Control": PICTURE_CACHE})


@router.post("/items/{item_id}/cover")
def set_cover(
    item_id: Id,
    body: NewCover,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    """Admins: make a found picture, or a picture at a link, the book's cover in
    Audiobookshelf (it fetches and keeps it)."""
    url = body.link
    if body.found:
        url = covers.found_url(body.found)
        if url is None:
            raise HTTPException(status_code=404, detail=tr("That picture is gone. Search again."))
    as_this_person(request, db, row, lambda abs_: abs_.post(f"/api/items/{item_id}/cover", {"url": url}))
    everything.forget()
    return {"ok": True}


@router.post("/items/{item_id}/cover/upload", max_body_size=covers.MAX_PICTURE)
async def upload_cover(
    item_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    """Admins: a picture from their computer or phone (the request's body, at
    most 10 MB) becomes the book's cover in Audiobookshelf."""
    if int(request.headers.get("content-length") or 0) > covers.MAX_PICTURE:
        raise HTTPException(status_code=413, detail=tr("That picture is bigger than 10 MB."))
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > covers.MAX_PICTURE:
            raise HTTPException(status_code=413, detail=tr("That picture is bigger than 10 MB."))
        chunks.append(chunk)
    content = b"".join(chunks)
    kind = covers.picture_kind(content)
    if kind is None:
        raise HTTPException(status_code=415, detail=tr("That isn't a picture (JPEG, PNG, WebP or GIF)."))
    name = f"cover.{EXTENSIONS[kind]}"
    await run_in_threadpool(
        as_this_person,
        request,
        db,
        row,
        lambda abs_: abs_.post_file(f"/api/items/{item_id}/cover", "cover", name, content, kind),
    )
    everything.forget()
    return {"ok": True}


def media_body(d: Details) -> dict:
    """The details as Audiobookshelf's PATCH /api/items/:id/media takes them."""
    md: dict = {}
    simple = {
        "title": d.title,
        "subtitle": d.subtitle,
        "description": d.description,
        "publisher": d.publisher,
        "publishedYear": d.published_year,
        "isbn": d.isbn,
        "language": d.language,
    }
    for key, value in simple.items():
        if value is not None:
            md[key] = value.strip() or None
    if d.authors is not None:
        md["authors"] = [{"name": n.strip()} for n in d.authors if n.strip()]
    if d.narrators is not None:
        md["narrators"] = [n.strip() for n in d.narrators if n.strip()]
    if d.series is not None:
        md["series"] = [
            {"name": s.name.strip(), "sequence": (s.sequence or "").strip() or None} for s in d.series
        ]
    if d.genres is not None:
        md["genres"] = [g.strip() for g in d.genres if g.strip()]
    body: dict = {"metadata": md}
    if d.tags is not None:
        body["tags"] = [t.strip() for t in d.tags if t.strip()]
    return body


@router.patch("/items/{item_id}/details")
def save_details(
    item_id: Id,
    body: Details,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    """Admins: correct a book's details in Audiobookshelf."""
    payload = media_body(body)
    if not payload["metadata"] and "tags" not in payload:
        raise HTTPException(status_code=422, detail=tr("Nothing to change."))
    as_this_person(request, db, row, lambda abs_: abs_.patch(f"/api/items/{item_id}/media", payload))
    everything.forget()
    return {"ok": True}
