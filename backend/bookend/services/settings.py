"""Each person's settings, saved with their account so all their devices use
them. For now these are the player's amounts from the approved design: every
one can be changed, within the ranges below.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from ..models import AccountSettings, BookSpeed
from ..words import tr

log = logging.getLogger(__name__)

SPEED_MIN, SPEED_MAX = 0.5, 3.0


class PlayerSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speed: float = Field(1.0, ge=SPEED_MIN, le=SPEED_MAX)
    speed_step: Literal[0.05, 0.1, 0.25] = 0.1
    remember_speed_per_book: bool = True
    rewind_seconds: int = Field(10, ge=5, le=60)
    forward_seconds: int = Field(30, ge=5, le=120)
    # 0 turns a double tap off.
    double_tap_forward_seconds: int = Field(30, ge=0, le=120)
    double_tap_back_seconds: int = Field(10, ge=0, le=60)
    restart_chapter_after_seconds: int = Field(3, ge=0, le=30)
    # What next/previous on headphones, in the car and on the lock screen do.
    headphone_buttons: Literal["skip", "chapter"] = "skip"
    sleep_minutes: list[int] = Field(
        default_factory=lambda: [5, 10, 15, 30, 45, 60], min_length=1, max_length=8
    )
    sleep_fade_seconds: int = Field(30, ge=0, le=120)
    save_every_seconds: int = Field(15, ge=5, le=60)

    @field_validator("speed")
    @classmethod
    def _round_speed(cls, v: float) -> float:
        return round(v, 2)

    @field_validator("double_tap_forward_seconds", "double_tap_back_seconds")
    @classmethod
    def _off_or_five(cls, v: int) -> int:
        if 0 < v < 5:
            raise ValueError(tr("Use 0 to turn it off, or at least 5 seconds."))
        return v

    @field_validator("sleep_minutes")
    @classmethod
    def _sleep_choices(cls, v: list[int]) -> list[int]:
        if any(m < 1 or m > 480 for m in v):
            raise ValueError(tr("Sleep timer choices are 1 to 480 minutes."))
        return sorted(set(v))


class ReaderSettings(BaseModel):
    """How books and comics look in the readers."""

    model_config = ConfigDict(extra="forbid")

    # "book" keeps the book's own font.
    font: Literal["book", "serif", "sans"] = "book"
    text_size: int = Field(100, ge=70, le=250)  # percent
    line_spacing: float = Field(1.5, ge=1.0, le=2.5)
    margins: Literal["small", "medium", "large"] = "medium"
    # black: for OLED screens; eink: pure black on white, no motion;
    # night: amber text on black, little blue light.
    theme: Literal["light", "sepia", "dark", "black", "eink", "night"] = "dark"
    # Over any theme, books and comics alike: a warm amber tint and a dimmer,
    # both percent (dim stops at 80 so the page never goes black).
    warmth: int = Field(0, ge=0, le=100)
    dim: int = Field(0, ge=0, le=80)
    # Turn pages with a tap or a swipe, or scroll down the book.
    layout: Literal["pages", "scroll"] = "pages"
    comic_fit: Literal["screen", "width", "height"] = "screen"
    # "auto": right to left in manga libraries, left to right elsewhere.
    comic_direction: Literal["auto", "ltr", "rtl"] = "auto"
    # Pages at a time. "auto": two side by side when the window is wider
    # than it is tall, one when it is upright.
    comic_spread: Literal["auto", "single", "double"] = "auto"

    @field_validator("line_spacing")
    @classmethod
    def _round_spacing(cls, v: float) -> float:
        return round(v, 2)


GROUPS: dict[str, type[BaseModel]] = {"player": PlayerSettings, "reader": ReaderSettings}
DEFAULTS = PlayerSettings()


def _fit(cls: type[BaseModel], raw: str | None) -> BaseModel:
    """Saved settings as ``cls``: what was saved, with the defaults for
    anything that wasn't (or that no longer fits a range)."""
    try:
        saved = json.loads(raw or "{}")
    except ValueError:
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    known = {k: v for k, v in saved.items() if k in cls.model_fields}
    try:
        return cls(**known)
    except ValidationError:
        good = {}
        for key, value in known.items():
            try:
                cls(**{key: value})
                good[key] = value
            except ValidationError:
                log.info("Setting %s=%r no longer fits; using the default", key, value)
        return cls(**good)


def load(db: Session, account_id: int, group: str) -> BaseModel:
    row = db.get(AccountSettings, account_id)
    return _fit(GROUPS[group], getattr(row, group) if row else None)


def save(db: Session, account_id: int, group: str, settings: BaseModel) -> BaseModel:
    row = db.get(AccountSettings, account_id)
    if row is None:
        row = AccountSettings(account_id=account_id)
        db.add(row)
    setattr(row, group, settings.model_dump_json())
    row.updated_at = int(time.time())
    db.commit()
    return settings


def player_settings(db: Session, account_id: int) -> PlayerSettings:
    return load(db, account_id, "player")  # type: ignore[return-value]


def book_speed(db: Session, account_id: int, item_id: str) -> float | None:
    row = db.get(BookSpeed, (account_id, item_id))
    return row.speed if row else None


def save_book_speed(db: Session, account_id: int, item_id: str, speed: float) -> None:
    row = db.get(BookSpeed, (account_id, item_id))
    if row is None:
        row = BookSpeed(account_id=account_id, item_id=item_id)
        db.add(row)
    row.speed = round(speed, 2)
    row.updated_at = int(time.time())
    db.commit()


def starting_speed(db: Session, account_id: int, item_id: str) -> float:
    """The speed a book starts at: its own when speeds are remembered per
    book and it has one, otherwise the person's usual speed."""
    settings = player_settings(db, account_id)
    if settings.remember_speed_per_book:
        own = book_speed(db, account_id, item_id)
        if own is not None:
            return own
    return settings.speed
