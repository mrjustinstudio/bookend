"""Admin pages' server side: the Connections and Users pages, and the setup checklist."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..db import get_session
from ..models import Account
from ..services import connections, setup
from ..words import tr
from .common import abs_transport

router = APIRouter(prefix="/admin", tags=["admin"])

Kind = Literal["abs_admin", "kavita", "bindarr", "google_books", "navidrome"]


class NewKey(BaseModel):
    key: str = Field(min_length=8, max_length=4096)


class NavidromeAccount(BaseModel):
    # Checked by navidrome.clean_url, which says what's wrong with an address.
    url: str = Field(max_length=500)
    username: str = Field(min_length=1, max_length=128)
    # Blank: keep the password saved before (changing the address or user).
    password: str = Field("", max_length=1024)


def _transport(request: Request, kind: str):
    if kind == connections.KAVITA:
        return getattr(request.app.state, "kavita_transport", None)
    if kind == connections.BINDARR:
        return getattr(request.app.state, "bindarr_transport", None)
    if kind == connections.GOOGLE_BOOKS:
        return None  # rating_lookups.google_transport, in tests
    if kind == connections.NAVIDROME:
        return getattr(request.app.state, "navidrome_transport", None)
    return abs_transport(request)


class SkipStep(BaseModel):
    step: str = Field(max_length=32)
    skipped: bool = True


class Flag(BaseModel):
    on: bool = True


@router.get("/setup")
def get_setup(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    """The setup checklist: each connection's step, and how many are left."""
    return setup.summary(db)


@router.post("/setup/skip")
def skip_step(
    body: SkipStep, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    if body.step not in setup.STEP_IDS:
        raise HTTPException(status_code=404, detail=tr("There's no such step."))
    if body.step in setup.REQUIRED:
        raise HTTPException(status_code=400, detail=tr("Bookend needs this one, so it can't be skipped."))
    return setup.skip(db, body.step, body.skipped)


@router.post("/setup/hidden")
def hide_setup(body: Flag, _: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    """Hide (or bring back) the "Setup not finished" strip, for every admin."""
    return setup.set_flag(db, setup.HIDDEN, body.on)


@router.post("/setup/seen")
def seen_setup(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    """The checklist was opened once, so a new Bookend stops opening it by itself."""
    return setup.set_flag(db, setup.SEEN, True)


@router.get("/connections")
def get_connections(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return connections.status(db)


# Before the route below, which would take "navidrome" as a key's kind.
@router.put("/connections/navidrome")
def save_navidrome(
    body: NavidromeAccount,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    """Navidrome's address and account, checked by signing in before they're kept."""
    try:
        connections.save_navidrome(
            db,
            body.url,
            body.username,
            body.password,
            admin.username,
            _transport(request, connections.NAVIDROME),
        )
    except connections.KeyProblem as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return connections.status(db)


@router.put("/connections/{kind}")
def save_key(
    kind: Kind,
    body: NewKey,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    if kind == connections.NAVIDROME:
        raise HTTPException(
            status_code=422, detail=tr("Navidrome takes an address, a user name and a password.")
        )
    try:
        connections.save(db, kind, body.key, admin.username, _transport(request, kind))
    except connections.KeyProblem as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    if kind == connections.ABS_ADMIN:
        request.app.state.matcher.wake()  # matching listens as this key
    return connections.status(db)


@router.post("/connections/{kind}/check")
def check_key(
    kind: Kind, request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    try:
        connections.check_again(db, kind, _transport(request, kind))
    except connections.NotConnected as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    return connections.status(db)


@router.delete("/connections/{kind}")
def remove_key(
    kind: Kind, request: Request, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    connections.remove(db, kind, admin.username)
    if kind == connections.ABS_ADMIN:
        request.app.state.matcher.wake()
    return connections.status(db)
