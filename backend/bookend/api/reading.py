"""The ebook reader's server side: the book file and the reading place."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import current_sign_in
from ..db import get_session
from ..models import SignIn
from ..services import reading
from .common import as_this_person, may_have
from .playback import pass_through

router = APIRouter(tags=["reader"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]

# The file is only ever opened by Bookend's reader. These stop a browser
# showing it as a page of Bookend's own if someone opens the link itself.
FILE_HEADERS = {
    "content-disposition": "attachment",
    "content-security-policy": "sandbox; default-src 'none'",
}


class ReadingPlace(BaseModel):
    # An EPUB CFI, or a page number for PDFs; the reader decides.
    location: str = Field(min_length=1, max_length=4000)
    fraction: float = Field(ge=0, le=1)


@router.get("/items/{item_id}/ebook")
async def get_ebook(
    item_id: Id, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> Response:
    """The book's ebook file, as ABS has it. ABS checks the person may see
    the book; Bookend checks they may have it as an ebook."""
    await may_have(request, db, row, item_id, "ebooks")
    return await pass_through(request, db, row, f"/api/items/{item_id}/ebook", extra_headers=FILE_HEADERS)


@router.get("/items/{item_id}/reading")
def get_place(
    item_id: Id, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    return as_this_person(request, db, row, lambda abs_: reading.place(abs_, item_id))


@router.put("/items/{item_id}/reading")
def save_place(
    item_id: Id,
    body: ReadingPlace,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    as_this_person(
        request, db, row, lambda abs_: reading.save_place(abs_, item_id, body.location, body.fraction)
    )
    return {"saved": True}
