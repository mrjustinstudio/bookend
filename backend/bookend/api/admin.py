"""Admin pages' server side: the Connections and Users pages."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..db import get_session
from ..models import Account
from ..services import connections
from .common import abs_transport

router = APIRouter(prefix="/admin", tags=["admin"])

Kind = Literal["abs_admin", "kavita", "bindarr"]


class NewKey(BaseModel):
    key: str = Field(min_length=8, max_length=4096)


def _transport(request: Request, kind: str):
    if kind == connections.KAVITA:
        return getattr(request.app.state, "kavita_transport", None)
    if kind == connections.BINDARR:
        return getattr(request.app.state, "bindarr_transport", None)
    return abs_transport(request)


@router.get("/connections")
def get_connections(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return connections.status(db)


@router.put("/connections/{kind}")
def save_key(
    kind: Kind,
    body: NewKey,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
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
