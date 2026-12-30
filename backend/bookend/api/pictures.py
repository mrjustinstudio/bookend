"""Pictures people put up as covers: choose your own cover for a book or a
comic (only you see it), artwork for a collection (an admin can choose a
shared collection's for everyone), and the gallery of what everyone has put
up for each, where whose a picture is stays hidden."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..auth import current_sign_in
from ..db import get_session
from ..models import PersonalCollection, Picture, SignIn
from ..services import collections, covers, everything, limits, pictures
from ..words import tr
from .comics import with_kavita
from .common import as_this_person

router = APIRouter(tags=["pictures"])

PictureId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
Target = Annotated[str, Query(pattern=pictures.TARGET.pattern, max_length=100)]
KEEP = "private, max-age=31536000, immutable"  # a picture's address never shows anything else
PER_DAY = 300  # pictures one person can put up in a day


class Found(BaseModel):
    found: str = Field(pattern=r"^[0-9a-f]{32}$")  # a picture the cover search found


class Chosen(BaseModel):
    target: str = Field(pattern=pictures.TARGET.pattern, max_length=100)
    picture_id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")  # None: the usual cover
    everyone: bool = False  # admins, for a shared collection: what everyone sees


def _problem(e: covers.PictureError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


def _targets(request: Request, db: Session, row: SignIn, target: str) -> list[str]:
    """What a choice covers, once it's clear the person can see it: every
    copy of a book, or the one comic or collection."""
    kind, _, ident = target.partition(":")
    if kind == "abs":
        found = as_this_person(
            request, db, row, lambda abs_: everything.book_versions(abs_, db, row.account_id, ident)
        )
        ids = [v["id"] for v in found["versions"]]
        if not ids:
            raise HTTPException(status_code=404, detail=tr("Not found in Audiobookshelf."))
        return [f"abs:{i}" for i in ids]
    if kind == "kavita":
        if not row.account.sees_comics:
            raise HTTPException(status_code=403, detail=tr("Comics aren't turned on for you."))
        cards = with_kavita(request, db, everything.comic_cards)
        card = next((c for c in cards if str(c.get("id")) == ident), None)
        if card is None:
            raise HTTPException(status_code=404, detail=tr("Not found in Kavita's comics."))
        # People's pictures of it show it too: only for one they may read
        # (a reading order: one with a series they may read).
        person = limits.limits_for(db, row.account)
        if person.rated and not person.comics([card]):
            if person.unrated().comics([card]):
                raise limits.above_rating()
            raise HTTPException(status_code=404, detail=tr("Not found in Kavita's comics."))
        return [target]
    if kind == "mine":
        mine = db.get(PersonalCollection, int(ident)) if ident.isdigit() else None
        if mine is None or mine.account_id != row.account_id:
            raise HTTPException(status_code=404, detail=tr("That collection isn't there any more."))
        return [target]

    def shared(abs_):
        try:
            collections.find_shared(abs_, row.account_id, ident)
        except collections.CollectionProblem as e:
            raise HTTPException(status_code=e.status, detail=str(e)) from None

    as_this_person(request, db, row, shared)
    return [target]


@router.get("/pictures")
def get_gallery(
    target: Target,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """The pictures everyone has put up for a book, comic or collection, and
    the one the person chose (and, for a shared collection, everyone's)."""
    targets = _targets(request, db, row, target)
    shared = target.startswith("shared:")
    return {
        "target": target,
        "chosen": pictures.mine(db, row.account_id).get(target),
        "everyone": pictures.choice(db, None, target) if shared else None,
        "can_choose_for_everyone": shared and row.account.is_admin,
        "pictures": pictures.gallery(db, row.account_id, targets, row.account.is_admin),
    }


@router.get("/pictures/{picture_id}")
def show_picture(
    picture_id: PictureId,
    width: int | None = Query(None, ge=32, le=1600),
    _: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> Response:
    content = pictures.read(db, picture_id, width)
    if content is None:
        raise HTTPException(status_code=404, detail=tr("That picture was taken down."))
    return Response(content, media_type="image/webp", headers={"Cache-Control": KEEP})


def _keep(db: Session, row: SignIn, targets: list[str], content: bytes, choose: bool) -> dict:
    day_ago = int(time.time()) - 86400
    count = db.scalar(
        select(func.count()).where(Picture.account_id == row.account_id, Picture.created_at > day_ago)
    )
    if (count or 0) >= PER_DAY:
        raise HTTPException(
            status_code=429, detail=tr("That's a lot of pictures for one day. Try again tomorrow.")
        )
    try:
        pic = pictures.add(db, row.account_id, targets[0], content)
    except covers.PictureError as e:
        raise _problem(e) from None
    if choose:
        pictures.choose(db, row.account_id, targets, pic.id)
    return {"id": pic.id, "picture": pictures.address(pic.id), "chosen": choose}


@router.post("/pictures", max_body_size=covers.MAX_PICTURE)
async def upload_picture(
    target: Target,
    request: Request,
    choose: bool = True,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """A picture from the person's computer or phone (the request's body, at
    most 10 MB) for a book, comic or collection: into the gallery, and by
    default the one they see."""
    if int(request.headers.get("content-length") or 0) > covers.MAX_PICTURE:
        raise HTTPException(status_code=413, detail=tr("That picture is bigger than 10 MB."))
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > covers.MAX_PICTURE:
            raise HTTPException(status_code=413, detail=tr("That picture is bigger than 10 MB."))
        chunks.append(chunk)
    content = b"".join(chunks)
    targets = await run_in_threadpool(_targets, request, db, row, target)
    return await run_in_threadpool(_keep, db, row, targets, content, choose)


@router.post("/pictures/found")
def use_found(
    target: Target,
    body: Found,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """A picture the cover search found, as the person's own cover."""
    url = covers.found_url(body.found)
    if url is None:
        raise HTTPException(status_code=404, detail=tr("That picture is gone. Search again."))
    targets = _targets(request, db, row, target)
    try:
        content, _ = covers.fetch(url, transport=getattr(request.app.state, "picture_transport", None))
    except covers.PictureError as e:
        raise _problem(e) from None
    return _keep(db, row, targets, content, True)


@router.put("/pictures/choice")
def choose_picture(
    body: Chosen, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    """Choose a picture from the gallery, or go back to the usual cover."""
    if body.everyone and not (row.account.is_admin and body.target.startswith("shared:")):
        raise HTTPException(
            status_code=403, detail=tr("Only admins choose a shared collection's picture for everyone.")
        )
    if body.picture_id is not None and db.get(Picture, body.picture_id) is None:
        raise HTTPException(status_code=404, detail=tr("That picture was taken down."))
    targets = _targets(request, db, row, body.target)
    pictures.choose(db, None if body.everyone else row.account_id, targets, body.picture_id)
    return {"ok": True}


@router.delete("/pictures/{picture_id}")
def remove_picture(
    picture_id: PictureId, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    """Take a picture down: its uploader, or an admin (any picture)."""
    pic = db.get(Picture, picture_id)
    if pic is None:
        raise HTTPException(status_code=404, detail=tr("That picture was taken down."))
    if not (row.account.is_admin or pic.account_id == row.account_id):
        raise HTTPException(
            status_code=403, detail=tr("Only the person who put it up, or an admin, can take it down.")
        )
    pictures.remove(db, picture_id)
    return {"ok": True}
