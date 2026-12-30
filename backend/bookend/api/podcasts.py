"""Podcasts: Audiobookshelf's podcast libraries (services/podcasts.py), for
everyone an admin lets hear them. Episodes play through the same listening
sessions as books (api/playback.py); their audio comes through Bookend."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import current_sign_in
from ..db import get_session
from ..models import SignIn
from ..services import limits, playback, podcasts
from ..words import tr
from .common import as_this_person, may_have
from .playback import CLOCK_SKEW_MS, OfflinePlace, PlayRequest, _now_ms, pass_through, start_session

router = APIRouter(prefix="/podcasts", tags=["podcasts"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
EpisodeId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


def listener(row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)) -> SignIn:
    """The signed-in person, if podcasts are turned on for them."""
    if "podcasts" not in limits.limits_for(db, row.account).kinds:
        raise limits.turned_off("podcasts")
    return row


class EpisodesFinished(BaseModel):
    episode_ids: list[EpisodeId] = Field(min_length=1, max_length=500)
    finished: bool


@router.get("")
def get_podcasts(
    request: Request, row: SignIn = Depends(listener), db: Session = Depends(get_session)
) -> dict:
    """The Podcasts page: episodes you're partway through, the newest
    episodes, and every show (with how many new episodes each has)."""
    return as_this_person(request, db, row, lambda abs_: podcasts.home(abs_, row.account_id))


@router.get("/libraries")
def get_libraries(
    request: Request, row: SignIn = Depends(listener), db: Session = Depends(get_session)
) -> list[dict]:
    """The podcast libraries Audiobookshelf lets the person see (the apps show
    Podcasts only when there is one)."""
    return as_this_person(request, db, row, podcasts.podcast_libraries)


@router.get("/shows/{item_id}")
def get_show(
    item_id: Id,
    request: Request,
    sort: Literal["newest", "oldest"] = Query("newest"),
    row: SignIn = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    return as_this_person(request, db, row, lambda abs_: podcasts.show(abs_, item_id, sort=sort))


@router.get("/shows/{item_id}/episodes/{episode_id}")
def get_episode(
    item_id: Id,
    episode_id: Id,
    request: Request,
    row: SignIn = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    return as_this_person(request, db, row, lambda abs_: podcasts.episode(abs_, item_id, episode_id))


@router.post("/shows/{item_id}/episodes/{episode_id}/play")
def play_episode(
    item_id: Id,
    episode_id: Id,
    body: PlayRequest,
    request: Request,
    row: SignIn = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    """Start (or carry on with) an episode, where you stopped on any device."""
    return start_session(request, db, row, item_id, body, episode_id)


@router.post("/shows/{item_id}/finished")
def mark_finished(
    item_id: Id,
    body: EpisodesFinished,
    request: Request,
    row: SignIn = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    """Mark one episode or many played (or not played)."""
    n = as_this_person(
        request, db, row, lambda abs_: podcasts.set_finished(abs_, item_id, body.episode_ids, body.finished)
    )
    return {"changed": n}


@router.get("/shows/{item_id}/episodes/{episode_id}/saving")
def files_for_saving(
    item_id: Id,
    episode_id: Id,
    request: Request,
    row: SignIn = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    """An episode's audio file, for a phone to play it with no connection."""
    if not row.account.can_download:
        raise HTTPException(
            status_code=403,
            detail=tr("Saving to your phone is turned off for your account. Ask whoever runs Bookend."),
        )
    return as_this_person(request, db, row, lambda abs_: podcasts.for_saving(abs_, item_id, episode_id))


@router.post("/shows/{item_id}/episodes/{episode_id}/place")
def save_offline_place(
    item_id: Id,
    episode_id: Id,
    body: OfflinePlace,
    request: Request,
    row: SignIn = Depends(listener),
    db: Session = Depends(get_session),
) -> dict:
    """A place a phone reached in an episode while offline (as for books)."""

    def save(abs_):
        limits.require(abs_, item_id, "podcasts")
        return playback.save_offline_place(
            abs_,
            item_id,
            body.current_time,
            body.duration,
            min(body.listened_at, _now_ms() + CLOCK_SKEW_MS),
            episode_id,
        )

    return as_this_person(request, db, row, save)


@router.get("/shows/{item_id}/audio/{file_id}")
async def get_audio(
    item_id: Id,
    file_id: Id,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> Response:
    """An episode's audio file. ABS checks the person may hear the podcast;
    Bookend checks podcasts are on for them and the podcast's rating."""
    await may_have(request, db, row, item_id, "podcasts")
    return await pass_through(request, db, row, f"/api/items/{item_id}/file/{file_id}", audio_only=True)
