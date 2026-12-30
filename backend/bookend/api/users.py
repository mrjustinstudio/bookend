"""The Users page (admins) and "Delete my account" (everyone)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import clear_session_cookie, client_ip, current_account, current_sign_in, require_admin
from ..db import get_session
from ..models import Account, SignIn
from ..services import connections, my_data, users
from ..words import tr
from .auth import forgive_try, start_try, try_succeeded
from .common import abs_transport, as_this_person, password_problem

router = APIRouter(tags=["users"])

UserId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
LibraryId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
# What someone sees (services/limits.py).
Kind = Literal["audiobooks", "ebooks", "podcasts", "comics", "music"]
# The highest age rating someone sees ("adult": no limit).
Rating = Literal["kids", "teen", "adult"]


class NewUser(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^[^\s/\\]+$")
    password: str = Field(max_length=256)
    type: Literal["user", "guest", "admin"] = "user"
    can_download: bool = False
    # None: every library.
    libraries: list[LibraryId] | None = Field(None, max_length=200)
    comics: bool = False
    # None: audiobooks and ebooks, and comics when ``comics`` says so.
    kinds: list[Kind] | None = Field(None, max_length=5)
    max_rating: Rating = "adult"


class UserChange(BaseModel):
    password: str | None = Field(None, max_length=256)
    type: Literal["user", "guest", "admin"] | None = None
    is_active: bool | None = None
    can_download: bool | None = None
    libraries: list[LibraryId] | None = Field(None, max_length=200)
    comics: bool | None = None
    kinds: list[Kind] | None = Field(None, max_length=5)
    max_rating: Rating | None = None


class Confirm(BaseModel):
    password: str = Field(min_length=1, max_length=256)


def _problem(e: users.UserProblem) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


def _not_connected(e: connections.NotConnected) -> HTTPException:
    return HTTPException(status_code=503, detail=str(e))


@router.get("/admin/users")
def list_users(
    request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    try:
        return users.list_users(db, abs_transport(request))
    except connections.NotConnected as e:
        raise _not_connected(e) from None
    except users.UserProblem as e:
        raise _problem(e) from None


@router.post("/admin/users")
def add_user(
    body: NewUser,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    problem = password_problem(body.password, body.username)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    try:
        return users.add_user(
            db,
            username=body.username,
            password=body.password,
            kind=body.type,
            can_download=body.can_download,
            libraries=body.libraries,
            comics=body.comics,
            kinds=body.kinds,
            max_rating=body.max_rating,
            by=admin.username,
            transport=abs_transport(request),
        )
    except connections.NotConnected as e:
        raise _not_connected(e) from None
    except users.UserProblem as e:
        raise _problem(e) from None


@router.patch("/admin/users/{user_id}")
def change_user(
    user_id: UserId,
    body: UserChange,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    change = body.model_dump(exclude_unset=True)
    if body.password is not None:
        problem = password_problem(body.password)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    if user_id == admin.abs_user_id and (body.is_active is False or body.type in ("user", "guest")):
        raise HTTPException(
            status_code=422, detail=tr("You can't turn off your own account or take away your own admin.")
        )
    try:
        return users.change_user(
            db, user_id, change, by=admin.username, by_type=admin.abs_type, transport=abs_transport(request)
        )
    except connections.NotConnected as e:
        raise _not_connected(e) from None
    except users.UserProblem as e:
        raise _problem(e) from None


@router.delete("/admin/users/{user_id}")
def remove_user(
    user_id: UserId,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    if user_id == admin.abs_user_id:
        raise HTTPException(status_code=422, detail=tr("To remove your own account, use Delete my account."))
    try:
        users.remove_user(
            db, user_id, by=admin.username, by_type=admin.abs_type, transport=abs_transport(request)
        )
    except connections.NotConnected as e:
        raise _not_connected(e) from None
    except users.UserProblem as e:
        raise _problem(e) from None
    return {"removed": True}


@router.post("/me/delete")
def delete_my_account(
    body: Confirm,
    request: Request,
    response: Response,
    account: Account = Depends(current_account),
    db: Session = Depends(get_session),
) -> dict:
    """Delete the signed-in person's account, after their password. This
    removes their Audiobookshelf user too, with their progress."""
    start_try(request, account.username)
    try:
        users.delete_own_account(
            db, account, body.password, ip=client_ip(request), transport=abs_transport(request)
        )
    except users.UserProblem as e:
        if str(e) != tr("That password isn't right."):
            forgive_try(request, account.username)
        raise _problem(e) from None
    try_succeeded(request, account.username)
    clear_session_cookie(response, request)
    return {"deleted": True}


def _my_export(request: Request, db: Session, row: SignIn) -> dict:
    """Everything kept about the signed-in person (services/my_data.py),
    with their own progress from Audiobookshelf when it answers."""
    try:
        me = as_this_person(request, db, row, lambda abs_: abs_.get("/api/me") or {})
    except HTTPException as e:
        if e.status_code == 401:
            raise
        me = None  # Bookend's part still comes; the file says Audiobookshelf's didn't
    return my_data.export_for(db, row.account, me)


def _download(body: bytes | str, kind: str, ending: str) -> Response:
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    return Response(
        body,
        media_type=kind,
        headers={
            "Content-Disposition": f'attachment; filename="bookend-my-data-{day}.{ending}"',
            # Someone's own data: never kept by a browser or a proxy.
            "Cache-Control": "no-store",
        },
    )


@router.get("/me/export", response_class=Response)
def export_my_data(
    request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
):
    """Download everything Bookend keeps about you, as JSON (gap 8)."""
    data = _my_export(request, db, row)
    return _download(json.dumps(data, indent=2, ensure_ascii=False), "application/json", "json")


@router.get("/me/export.zip", response_class=Response)
def export_my_data_zip(
    request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
):
    """The same, with each list as a CSV file, zipped."""
    return _download(my_data.as_zip(_my_export(request, db, row)), "application/zip", "zip")
