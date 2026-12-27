"""The Users page (admins) and "Delete my account" (everyone)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import clear_session_cookie, client_ip, current_account, require_admin
from ..db import get_session
from ..models import Account
from ..services import connections, users
from .auth import forgive_try, start_try, try_succeeded
from .common import abs_transport, password_problem

router = APIRouter(tags=["users"])

UserId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
LibraryId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class NewUser(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^[^\s/\\]+$")
    password: str = Field(max_length=256)
    type: Literal["user", "guest", "admin"] = "user"
    can_download: bool = False
    # None: every library.
    libraries: list[LibraryId] | None = Field(None, max_length=200)
    comics: bool = False


class UserChange(BaseModel):
    password: str | None = Field(None, max_length=256)
    type: Literal["user", "guest", "admin"] | None = None
    is_active: bool | None = None
    can_download: bool | None = None
    libraries: list[LibraryId] | None = Field(None, max_length=200)
    comics: bool | None = None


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
            status_code=422, detail="You can't turn off your own account or take away your own admin."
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
        raise HTTPException(status_code=422, detail="To remove your own account, use Delete my account.")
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
        if str(e) != "That password isn't right.":
            forgive_try(request, account.username)
        raise _problem(e) from None
    try_succeeded(request, account.username)
    clear_session_cookie(response, request)
    return {"deleted": True}
