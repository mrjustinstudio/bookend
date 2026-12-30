"""Music: Navidrome's artists, albums, playlists and songs, for everyone an
admin lets see music (services/music.py). Songs and covers come through
Bookend, so phones and the TV need only Bookend's address."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from typing import Annotated, Literal, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import current_account
from ..db import get_session
from ..models import Account
from ..services import limits, listening, music
from ..services.navidrome import Navidrome, NavidromeError
from .library import PICTURE_CACHE

router = APIRouter(prefix="/music", tags=["music"])

T = TypeVar("T")
MusicId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_.-]{1,80}$")]
# Navidrome refuses many cover requests at once; Bookend asks a few at a time.
_covers = threading.BoundedSemaphore(4)
# What a song's answer may carry through to the person's player.
PASSED_HEADERS = ("content-type", "content-length", "content-range", "accept-ranges", "last-modified", "etag")


class Played(BaseModel):
    # False: playing now; True: heard (Navidrome counts it as played).
    submission: bool = False


def listener(
    account: Account = Depends(current_account), db: Session = Depends(get_session)
) -> limits.Limits:
    """The person's limits, if they may hear music."""
    person = limits.limits_for(db, account)
    if "music" in person.kinds:
        return person
    if "music" in account.allowed_kinds:
        raise HTTPException(status_code=503, detail=str(music.NotConnected()))
    raise limits.turned_off("music")


def problem(e: NavidromeError) -> HTTPException:
    return HTTPException(status_code=e.status if e.status in (403, 404, 503, 504) else 502, detail=str(e))


def with_navidrome(request: Request, db: Session, fn: Callable[[Navidrome], T]) -> T:
    transport = getattr(request.app.state, "navidrome_transport", None)
    try:
        with music.client(db, transport) as nd:
            return fn(nd)
    except NavidromeError as e:
        raise problem(e) from None


@router.get("/artists")
def get_artists(
    request: Request, person: limits.Limits = Depends(listener), db: Session = Depends(get_session)
) -> list[dict]:
    return with_navidrome(request, db, lambda nd: music.artists(nd, person))


@router.get("/artists/{artist_id}")
def get_artist(
    artist_id: MusicId,
    request: Request,
    person: limits.Limits = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    return with_navidrome(request, db, lambda nd: music.artist(nd, person, artist_id))


@router.get("/albums")
def get_albums(
    request: Request,
    sort: Literal["newest", "name", "random", "played", "often"] = "newest",
    page: int = Query(1, ge=1, le=1000),
    size: int = Query(60, ge=1, le=200),
    person: limits.Limits = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    return with_navidrome(request, db, lambda nd: music.albums(nd, person, sort, page, size))


@router.get("/albums/{album_id}")
def get_album(
    album_id: MusicId,
    request: Request,
    person: limits.Limits = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    return with_navidrome(request, db, lambda nd: music.album(nd, person, album_id))


@router.get("/playlists")
def get_playlists(
    request: Request, _: limits.Limits = Depends(listener), db: Session = Depends(get_session)
) -> list[dict]:
    return with_navidrome(request, db, music.playlists)


@router.get("/playlists/{playlist_id}")
def get_playlist(
    playlist_id: MusicId,
    request: Request,
    person: limits.Limits = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    return with_navidrome(request, db, lambda nd: music.playlist(nd, person, playlist_id))


@router.get("/search")
def search(
    request: Request,
    q: str = Query(min_length=1, max_length=200),
    person: limits.Limits = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    return with_navidrome(request, db, lambda nd: music.search(nd, person, q.strip()))


@router.get("/cover/{art_id}")
def get_cover(
    art_id: MusicId,
    request: Request,
    width: int = Query(600, ge=32, le=1200),
    _: limits.Limits = Depends(listener),
    db: Session = Depends(get_session),
) -> Response:
    def fetch(nd: Navidrome) -> tuple[bytes, str]:
        with _covers:
            r = nd.open("getCoverArt", id=art_id, size=width)
            try:
                return r.read(), r.headers.get("content-type", "image/jpeg")
            finally:
                r.close()

    content, kind = with_navidrome(request, db, fetch)
    return Response(content, media_type=kind, headers={"Cache-Control": PICTURE_CACHE})


@router.get("/stream/{song_id}")
def stream(
    song_id: MusicId,
    request: Request,
    person: limits.Limits = Depends(listener),
    db: Session = Depends(get_session),
) -> StreamingResponse:
    """A song, as Navidrome has it (no converting), with seeking (Range)."""
    transport = getattr(request.app.state, "navidrome_transport", None)
    try:
        nd = music.client(db, transport)
    except NavidromeError as e:
        raise problem(e) from None
    try:
        music.may_play(nd, person, song_id)
        listening.heard(person.account_id, "music")
        wanted = request.headers.get("range")
        r = nd.open("stream", headers={"Range": wanted} if wanted else None, id=song_id, format="raw")
    except NavidromeError as e:
        nd.close()
        raise problem(e) from None

    def body() -> Iterator[bytes]:
        try:
            yield from r.iter_bytes(64 * 1024)
        finally:
            r.close()
            nd.close()

    headers = {k: r.headers[k] for k in PASSED_HEADERS if k in r.headers}
    headers.setdefault("accept-ranges", "bytes")
    headers["cache-control"] = "private, max-age=3600"
    return StreamingResponse(
        body(), status_code=r.status_code, headers=headers, media_type=headers.get("content-type")
    )


@router.post("/played/{song_id}")
def played(
    song_id: MusicId,
    body: Played,
    request: Request,
    person: limits.Limits = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    """Tell Navidrome a song is playing now, or was heard."""

    def tell(nd: Navidrome) -> None:
        music.may_play(nd, person, song_id)
        listening.heard(person.account_id, "music")
        nd.scrobble(song_id, body.submission, int(time.time() * 1000) if body.submission else None)

    with_navidrome(request, db, tell)
    return {"ok": True}
