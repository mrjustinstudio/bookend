"""The player: listening sessions, saving the place, and the audio itself.

Audio comes through Bookend rather than straight from Audiobookshelf, so
browsers and phones only ever hold a Bookend key. Seeking works: the
browser's byte ranges are passed on to ABS and its answer comes back piece
by piece.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, update
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from ..auth import current_sign_in
from ..db import get_session
from ..models import PlaySession, SignIn
from ..services import limits, listening, playback, signin
from ..services.abs import AbsError
from ..services.settings import starting_speed
from ..words import tr
from .bounds import WhenMs
from .common import abs_args, abs_problem, as_this_person, may_have, signed_out

router = APIRouter(tags=["player"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
StreamFile = Annotated[str, Path(pattern=playback.STREAM_FILE.pattern)]
MimeType = Annotated[str, StringConstraints(pattern=r"^[a-z0-9.+-]{1,40}/[a-z0-9.+-]{1,60}$")]

# What a browser may ask about a byte range, and what comes back with audio.
ASK_HEADERS = ("range", "if-range")
PASS_HEADERS = (
    "content-type",
    "content-length",
    "content-range",
    "accept-ranges",
    "content-encoding",
    "last-modified",
    "etag",
)
# What the audio routes pass on. ABS hands out any file in a book's folder by
# its id; a web page or picture among them must never be served as a page of
# Bookend's own.
AUDIO_TYPES = ("audio/", "video/")
AUDIO_EXTRA = ("application/octet-stream", "application/vnd.apple.mpegurl", "application/x-mpegurl")
# Phones mark places they reached offline with their own clock; allow it to
# run this far ahead (ms).
CLOCK_SKEW_MS = 5 * 60 * 1000
# Forget sessions nobody has saved for in this long (ABS drops them after 36 h).
FORGET_AFTER_MS = 48 * 3600 * 1000


class PlayRequest(BaseModel):
    # The audio types this device can play, e.g. "audio/mpeg".
    mime_types: list[MimeType] = Field(default_factory=list, max_length=40)
    # Whether it can play a converted (HLS) stream, for the other types.
    can_play_hls: bool = False


class ListeningPlace(BaseModel):
    current_time: float = Field(ge=0, le=10_000_000)  # seconds into the book
    time_listened: float = Field(0, ge=0, le=86_400)  # seconds listened since the last save
    duration: float = Field(0, ge=0, le=10_000_000)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _device_id(row: SignIn) -> str:
    """One ABS device per Bookend sign-in. Nothing secret goes in it."""
    return f"bookend-{row.account.abs_user_id}-{row.id}-{row.created_at}"


def _own_session(db: Session, row: SignIn, session_id: str) -> PlaySession:
    ps = db.get(PlaySession, session_id)
    if ps is None or ps.account_id != row.account_id:
        raise HTTPException(
            status_code=404, detail=tr("That listening session has ended. Press play to start again.")
        )
    return ps


def start_session(
    request: Request, db: Session, row: SignIn, item_id: str, body: PlayRequest, episode_id: str | None = None
) -> dict:
    """Open a listening session for a book (or a podcast episode) and
    remember whose it is."""
    device = playback.device_info(device_id=_device_id(row), device_name=row.device)
    user_agent = (request.headers.get("user-agent") or "")[:300] or None

    def start(abs_):
        limits.require(abs_, item_id, "podcasts" if episode_id else "audiobooks")
        return playback.start(
            abs_,
            item_id,
            device=device,
            mime_types=body.mime_types,
            can_play_hls=body.can_play_hls,
            user_agent=user_agent,
            episode_id=episode_id,
        )

    session = as_this_person(request, db, row, start)
    now = _now_ms()
    db.execute(delete(PlaySession).where(PlaySession.last_saved_at < now - FORGET_AFTER_MS))
    db.merge(
        PlaySession(
            id=session["session_id"],
            account_id=row.account_id,
            item_id=session["item_id"],
            episode_id=session.get("episode_id"),
            converted=session["converted"],
            started_at=now // 1000,
            last_saved_at=now,
            last_place=session["start_time"],
        )
    )
    db.commit()
    listening.heard(row.account_id, session["session_id"])
    # The speed this book starts at (its own, or the person's usual one; a
    # podcast's episodes share the podcast's).
    session["speed"] = starting_speed(db, row.account_id, session["item_id"])
    return session


@router.post("/items/{item_id}/play")
def start_playing(
    item_id: Id,
    body: PlayRequest,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    return start_session(request, db, row, item_id, body)


@router.get("/items/{item_id}/saving")
def files_for_saving(
    item_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """The audio files a phone saves to play a book offline. Only for people
    whose account may save books to their phone ("Can download" in
    Audiobookshelf)."""
    if not row.account.can_download:
        raise HTTPException(
            status_code=403,
            detail=tr("Saving books to your phone is turned off for your account. Ask whoever runs Bookend."),
        )

    def saving(abs_):
        limits.require(abs_, item_id, "audiobooks")
        return playback.for_saving(abs_, item_id)

    return as_this_person(request, db, row, saving)


class OfflinePlace(BaseModel):
    current_time: float = Field(ge=0, le=10_000_000)
    duration: float = Field(0, ge=0, le=10_000_000)
    listened_at: WhenMs  # when the phone got there, in ms since 1970


@router.post("/items/{item_id}/place")
def save_offline_place(
    item_id: Id,
    body: OfflinePlace,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """A place a phone reached while offline. ``saved`` is False when another
    device has listened since; then ``progress`` says where that is."""
    return as_this_person(
        request,
        db,
        row,
        lambda abs_: playback.save_offline_place(
            abs_, item_id, body.current_time, body.duration, min(body.listened_at, _now_ms() + CLOCK_SKEW_MS)
        ),
    )


@router.post("/play/{session_id}/save")
def save_place(
    session_id: Id,
    body: ListeningPlace,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Save the place. ``open`` is False when Audiobookshelf has forgotten
    the session; the place is saved anyway, and the app starts a new one."""
    ps = _own_session(db, row, session_id)
    still_open = as_this_person(
        request,
        db,
        row,
        lambda abs_: playback.save(
            abs_, ps.id, ps.item_id, body.current_time, body.time_listened, body.duration, ps.episode_id
        ),
    )
    # While Audiobookshelf answered, the row may have gone: the app's own
    # close, or a new session clearing old ones. Statements by id, not the
    # loaded row, so a row that's gone is no error.
    mine = PlaySession.id == session_id
    if still_open:
        kept = db.execute(
            update(PlaySession).where(mine).values(last_saved_at=_now_ms(), last_place=body.current_time)
        )
        still_open = kept.rowcount == 1
    else:
        db.execute(delete(PlaySession).where(mine))
    db.commit()
    if still_open:
        listening.heard(row.account_id, session_id)
    else:
        listening.stopped(row.account_id, session_id)
    return {"open": still_open}


@router.post("/play/{session_id}/close")
def close_session(
    session_id: Id,
    body: ListeningPlace,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    ps = _own_session(db, row, session_id)
    as_this_person(
        request,
        db,
        row,
        lambda abs_: playback.close(
            abs_, ps.id, ps.item_id, body.current_time, body.time_listened, body.duration, ps.episode_id
        ),
    )
    # Two closes at once (or a close and a save) may both get here.
    db.execute(delete(PlaySession).where(PlaySession.id == session_id))
    db.commit()
    listening.stopped(row.account_id, session_id)
    return {"closed": True}


@router.get("/play/{session_id}/place")
def check_place(
    session_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Whether another device moved the place on since this one last saved,
    and where it is now. The app asks when you press play after a pause."""
    ps = _own_session(db, row, session_id)
    progress = as_this_person(request, db, row, lambda abs_: playback.place(abs_, ps.item_id, ps.episode_id))
    moved = bool(
        progress
        and (progress["last_update"] or 0) > ps.last_saved_at + 1000
        and abs(progress["current_time"] - ps.last_place) > 2
    )
    return {"moved": moved, "progress": progress}


def is_audio(content_type: str) -> bool:
    kind = content_type.split(";")[0].strip().lower()
    return kind.startswith(AUDIO_TYPES) or kind in AUDIO_EXTRA


async def pass_through(
    request: Request,
    db: Session,
    row: SignIn,
    path: str,
    *,
    extra_headers: dict | None = None,
    audio_only: bool = False,
) -> Response:
    """A file from ABS, streamed on as it comes, with byte ranges. With
    ``audio_only``, anything ABS says isn't sound is refused."""
    ask = {h: v for h in ASK_HEADERS if (v := request.headers.get(h))}
    try:
        stream = await signin.open_stream(db, row, path, headers=ask, **abs_args(request))
    except signin.SignedOut:
        raise signed_out() from None
    except AbsError as e:
        raise abs_problem(e) from None
    status = stream.status
    if status >= 400 and status != 416:  # 416: that range isn't in the file
        await stream.aclose()
        raise abs_problem(AbsError(tr("Audiobookshelf answered {status}.", status=status), status))
    headers = {h: stream.headers[h] for h in PASS_HEADERS if h in stream.headers}
    headers.setdefault("content-type", "application/octet-stream")
    if audio_only and status != 416 and not is_audio(headers["content-type"]):
        await stream.aclose()
        raise HTTPException(status_code=415, detail=tr("That file isn't audio."))
    headers.update(extra_headers or {})
    return StreamingResponse(
        stream.chunks(), status_code=status, headers=headers, background=BackgroundTask(stream.aclose)
    )


@router.get("/items/{item_id}/audio/{file_id}")
async def get_audio(
    item_id: Id,
    file_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> Response:
    """One of a book's audio files, as ABS has it. ABS checks the person may
    hear the book; Bookend checks they may have it as an audiobook."""
    await may_have(request, db, row, item_id, "audiobooks")
    return await pass_through(request, db, row, f"/api/items/{item_id}/file/{file_id}", audio_only=True)


@router.get("/play/{session_id}/stream/{name}")
async def get_converted(
    session_id: Id,
    name: StreamFile,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> Response:
    """A piece of a stream ABS converts as it plays. ABS hands these to
    anyone who knows the session id, so Bookend checks the session is this
    person's first."""
    ps = _own_session(db, row, session_id)
    if not ps.converted:
        raise HTTPException(status_code=404, detail=tr("This book isn't being converted."))
    return await pass_through(request, db, row, f"/hls/{session_id}/{name}", audio_only=True)
