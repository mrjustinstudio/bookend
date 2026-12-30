"""Comics from Kavita, for people an admin lets see them."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Literal, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import current_account
from ..config import settings
from ..db import get_session
from ..models import Account
from ..services import comics, connections, limits
from ..services.kavita import KavitaClient, KavitaError
from ..words import tr
from .library import PICTURE_CACHE

router = APIRouter(prefix="/comics", tags=["comics"])
T = TypeVar("T")

KavitaId = Annotated[int, Path(ge=1, le=2_147_483_647)]
# A Kavita series, or a reading order (a folder of numbered comics shown as one).
SeriesId = Annotated[str, Path(pattern=r"^([1-9]\d{0,9}|order-[0-9a-f]{12})$")]


class SeriesDirection(BaseModel):
    """A series' page order for this person: "auto" goes back to their reader setting."""

    direction: Literal["auto", "ltr", "rtl"]


class ComicPlace(BaseModel):
    page: int = Field(ge=0, le=100_000)  # 0-based
    finished: bool | None = None


def comics_reader(account: Account = Depends(current_account)) -> Account:
    if not account.sees_comics:
        raise HTTPException(
            status_code=403, detail=tr("Comics aren't turned on for you. An admin can turn them on.")
        )
    return account


def limits_of(account: Account, db: Session) -> limits.Limits:
    return limits.limits_for(db, account)


def kavita_problem(e: KavitaError) -> HTTPException:
    if e.status == 404:
        return HTTPException(status_code=404, detail=tr("Not found in Kavita's comics."))
    return HTTPException(status_code=502, detail=str(e))


def with_kavita(request: Request, db: Session, fn: Callable[[KavitaClient], T]) -> T:
    try:
        key = connections.key_for(db, connections.KAVITA)
    except connections.NotConnected as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    transport = getattr(request.app.state, "kavita_transport", None)
    try:
        with KavitaClient(settings.kavita_url, key, transport=transport) as kavita:
            return fn(kavita)
    except KavitaError as e:
        raise kavita_problem(e) from None


@router.get("/libraries")
def get_libraries(
    request: Request, _: Account = Depends(comics_reader), db: Session = Depends(get_session)
) -> list[dict]:
    return with_kavita(request, db, comics.comic_libraries)


@router.get("/libraries/{library_id}/series")
def get_series_list(
    library_id: KavitaId,
    request: Request,
    sort: Literal["name", "added", "read", "issue"] = "name",
    page: int = Query(1, ge=1, le=10_000),
    size: int = Query(60, ge=1, le=200),
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> dict:
    return with_kavita(
        request,
        db,
        lambda k: comics.series_page(
            k, db, account.id, library_id, sort=sort, page=page, size=size, limits=limits_of(account, db)
        ),
    )


@router.get("/magazines")
def list_magazines(
    request: Request,
    size: int = Query(30, ge=1, le=100),
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> dict:
    """Kavita's magazine libraries (named "Magazines"), and their titles with
    the newest issue first."""
    return with_kavita(request, db, lambda k: comics.magazines(k, limits_of(account, db), size))


@router.get("/search")
def search(
    request: Request,
    q: str = Query(min_length=1, max_length=200),
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> list[dict]:
    return with_kavita(request, db, lambda k: comics.search(k, q.strip(), limits_of(account, db)))


@router.get("/continue")
def continue_reading(
    account: Account = Depends(comics_reader), db: Session = Depends(get_session)
) -> list[dict]:
    return comics.continue_reading(db, account.id, limits=limits_of(account, db))


@router.get("/series/{series_id}")
def get_series(
    series_id: SeriesId,
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> dict:
    if series_id.startswith("order-"):
        return with_kavita(
            request, db, lambda k: comics.order_detail(k, db, account.id, series_id, limits_of(account, db))
        )
    sid = int(series_id)
    if sid > 2_147_483_647:
        raise HTTPException(status_code=422, detail=tr("Not a Kavita series."))
    return with_kavita(
        request, db, lambda k: comics.series_detail(k, db, account.id, sid, limits_of(account, db))
    )


@router.put("/series/{series_id}/direction")
def set_series_direction(
    series_id: KavitaId,
    body: SeriesDirection,
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> dict:
    return with_kavita(
        request,
        db,
        lambda k: comics.set_direction(k, db, account.id, series_id, body.direction, limits_of(account, db)),
    )


@router.get("/chapters/{chapter_id}")
def get_chapter(
    chapter_id: KavitaId,
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> dict:
    return with_kavita(
        request, db, lambda k: comics.chapter(k, db, account.id, chapter_id, limits_of(account, db))
    )


@router.put("/chapters/{chapter_id}/place")
def save_place(
    chapter_id: KavitaId,
    body: ComicPlace,
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> dict:
    return with_kavita(
        request,
        db,
        lambda k: comics.save_place(
            k, db, account.id, chapter_id, body.page, body.finished, limits_of(account, db)
        ),
    )


def _picture(request: Request, db: Session, path: str, **params) -> Response:
    content, kind = with_kavita(request, db, lambda k: k.picture(path, **params))
    return Response(content, media_type=kind, headers={"Cache-Control": PICTURE_CACHE})


@router.get("/chapters/{chapter_id}/pages/{page}")
def get_page(
    chapter_id: KavitaId,
    page: Annotated[int, Path(ge=0, le=100_000)],
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> Response:
    """One page of a chapter, as a picture (0 is the first page)."""
    person = limits_of(account, db)
    if person.rated:
        with_kavita(request, db, lambda k: comics.may_read(person, comics.series_of(k, chapter_id)))
    return _picture(request, db, "/api/Reader/image", chapterId=chapter_id, page=page, extractPdf="false")


@router.get("/series/{series_id}/cover")
def get_series_cover(
    series_id: KavitaId,
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> Response:
    # Kavita's ids count up, so a cover is only for a series they may read.
    person = limits_of(account, db)
    if person.rated:
        try:
            comics.may_read(person, series_id)
        except KavitaError as e:
            raise kavita_problem(e) from None
    return _picture(request, db, "/api/Image/series-cover", seriesId=series_id)


@router.get("/chapters/{chapter_id}/cover")
def get_chapter_cover(
    chapter_id: KavitaId,
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> Response:
    person = limits_of(account, db)
    if person.rated:
        with_kavita(request, db, lambda k: comics.may_read(person, comics.series_of(k, chapter_id)))
    return _picture(request, db, "/api/Image/chapter-cover", chapterId=chapter_id)
