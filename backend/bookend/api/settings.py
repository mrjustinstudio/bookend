"""Settings saved with the account, and each book's remembered speed."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from .. import languages
from ..auth import current_account, current_sign_in
from ..db import get_session
from ..models import Account, AccountSettings, SignIn
from ..services import settings as svc
from ..words import keep, tr
from .common import account_out

router = APIRouter(tags=["settings"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]

# How each setting is called on the Settings page, for error messages.
LABELS = {
    "speed": keep("Speed"),
    "speed_step": keep("Speed steps"),
    "remember_speed_per_book": keep("Remember speed for each book"),
    "rewind_seconds": keep("Rewind button"),
    "forward_seconds": keep("Skip-forward button"),
    "double_tap_forward_seconds": keep("Double-tap right side"),
    "double_tap_back_seconds": keep("Double-tap left side"),
    "restart_chapter_after_seconds": keep("Previous chapter restarts the chapter after"),
    "headphone_buttons": keep("Headphone next/previous"),
    "sleep_minutes": keep("Sleep timer choices"),
    "sleep_fade_seconds": keep("Sleep timer fade-out"),
    "save_every_seconds": keep("Save your place every"),
    "font": keep("Font"),
    "text_size": keep("Text size"),
    "line_spacing": keep("Line spacing"),
    "margins": keep("Margins"),
    "theme": keep("Theme"),
    "warmth": keep("Warmth"),
    "dim": keep("Dim"),
    "layout": keep("Turning pages"),
    "comic_fit": keep("Fit comic pages"),
    "comic_direction": keep("Comic page order"),
    "comic_spread": keep("Comic pages at a time"),
}


class SettingsChange(BaseModel):
    # Only the settings that change; the rest stay as they are.
    player: dict[str, Any] = Field(default_factory=dict)
    reader: dict[str, Any] = Field(default_factory=dict)


class Language(BaseModel):
    # A code from languages.LANGUAGES, or empty for the device's own.
    language: str | None = Field(None, max_length=16)


class Speed(BaseModel):
    speed: float = Field(ge=svc.SPEED_MIN, le=svc.SPEED_MAX)


def _problem(e: ValidationError) -> HTTPException:
    first = e.errors()[0]
    field = str(first["loc"][0]) if first.get("loc") else ""
    message = str(first.get("msg", "")).removeprefix("Value error, ")
    label = LABELS.get(field, field)
    return HTTPException(status_code=422, detail=f"{tr(label)}: {message}" if label else message)


def _out(db: Session, account_id: int) -> dict:
    out = {}
    for group, cls in svc.GROUPS.items():
        out[group] = svc.load(db, account_id, group).model_dump()
        out[f"{group}_defaults"] = cls().model_dump()
    return out


@router.get("/me/settings")
def get_settings(row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)) -> dict:
    return _out(db, row.account_id)


@router.patch("/me/settings")
def change_settings(
    body: SettingsChange, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    changes = {"player": body.player, "reader": body.reader}
    checked = {}
    for group, change in changes.items():
        if not change:
            continue
        cls = svc.GROUPS[group]
        unknown = sorted(set(change) - set(cls.model_fields))
        if unknown:
            raise HTTPException(
                status_code=422, detail=tr("Bookend has no setting called {name}.", name=unknown[0])
            )
        current = svc.load(db, row.account_id, group).model_dump()
        try:
            checked[group] = cls(**{**current, **change})
        except ValidationError as e:
            raise _problem(e) from None
    # Saved only once everything fits.
    for group, settings in checked.items():
        svc.save(db, row.account_id, group, settings)
    return _out(db, row.account_id)


@router.delete("/me/settings")
def reset_settings(
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
    group: Literal["player", "reader"] | None = None,
) -> dict:
    """Back to the defaults: one group, or all of them. Remembered book
    speeds stay."""
    saved = db.get(AccountSettings, row.account_id)
    if saved is not None:
        if group is None:
            db.delete(saved)
        else:
            setattr(saved, group, "{}")
        db.commit()
    return _out(db, row.account_id)


@router.put("/me/language")
def change_language(
    body: Language, account: Account = Depends(current_account), db: Session = Depends(get_session)
) -> dict:
    """The language Bookend speaks to you on every device; empty follows each
    device's own. Settings' Reset leaves it as it is."""
    code = languages.known(body.language) if body.language else None
    if body.language and code is None:
        raise HTTPException(status_code=422, detail=tr("Bookend doesn't speak that language yet."))
    languages.set_for(account, code)
    db.commit()
    return {"user": account_out(account, db)}


@router.put("/items/{item_id}/speed")
def remember_speed(
    item_id: Id, body: Speed, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    svc.save_book_speed(db, row.account_id, item_id, body.speed)
    return {"speed": round(body.speed, 2)}
