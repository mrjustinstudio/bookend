"""Bookmarks: places someone marks in a book, each with a note.

Audiobook bookmarks are Audiobookshelf's own (``/api/me/item/:id/bookmark``),
so they show in its apps too and follow the person everywhere. Each is a time
in the book and one line of text, which Bookend shows as the note (it starts
as the chapter's name). Audiobookshelf has nothing for ebooks (its bookmarks
are times), so ebook bookmarks are kept in Bookend's database.
"""

from __future__ import annotations

import time as time_
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import EbookBookmark
from .abs import AbsClient, AbsError

MAX_NOTE = 2000
MAX_PER_BOOK = 500


def _now_ms() -> int:
    return int(time_.time() * 1000)


# --- audiobooks (Audiobookshelf's own) --------------------------------------------


def _audio(b: dict) -> dict:
    return {
        "time": float(b.get("time") or 0),
        "note": str(b.get("title") or ""),
        "created_at": int(b.get("createdAt") or 0),
    }


def audio(abs_: AbsClient, item_id: str) -> list[dict]:
    """The person's bookmarks in an audiobook, in the order they come."""
    me = abs_.get("/api/me") or {}
    found = [_audio(b) for b in me.get("bookmarks") or [] if b.get("libraryItemId") == item_id]
    return sorted(found, key=lambda b: b["time"])


def _time_text(seconds: float) -> str:
    # Audiobookshelf finds a bookmark by Number(time) == its time, so send the
    # number exactly as it was kept (repr keeps every digit).
    return repr(float(seconds))


def add_audio(abs_: AbsClient, item_id: str, seconds: float, note: str) -> list[dict]:
    abs_.post(f"/api/me/item/{item_id}/bookmark", {"time": seconds, "title": note})
    return audio(abs_, item_id)


def change_audio(abs_: AbsClient, item_id: str, seconds: float, note: str) -> list[dict]:
    abs_.patch(f"/api/me/item/{item_id}/bookmark", {"time": seconds, "title": note})
    return audio(abs_, item_id)


def remove_audio(abs_: AbsClient, item_id: str, seconds: float) -> list[dict]:
    try:
        abs_.delete(f"/api/me/item/{item_id}/bookmark/{_time_text(seconds)}")
    except AbsError as e:
        if e.status != 404:  # already gone: fine
            raise
    return audio(abs_, item_id)


# --- ebooks (kept by Bookend) ------------------------------------------------------


def _ebook(b: EbookBookmark) -> dict[str, Any]:
    return {
        "id": b.id,
        "location": b.location,
        "fraction": b.fraction,
        "label": b.label,
        "note": b.note,
        "created_at": b.created_at,
        "updated_at": b.updated_at,
    }


def ebook(db: Session, account_id: int, item_id: str) -> list[dict]:
    """The person's bookmarks in an ebook, from the start of the book on."""
    rows = db.scalars(
        select(EbookBookmark)
        .where(EbookBookmark.account_id == account_id, EbookBookmark.item_id == item_id)
        .order_by(EbookBookmark.fraction, EbookBookmark.id)
    )
    return [_ebook(b) for b in rows]


class TooMany(Exception):
    pass


def add_ebook(
    db: Session, account_id: int, item_id: str, location: str, fraction: float, label: str, note: str
) -> list[dict]:
    """A new bookmark; one at the same place gets the new note instead."""
    same = db.scalar(
        select(EbookBookmark).where(
            EbookBookmark.account_id == account_id,
            EbookBookmark.item_id == item_id,
            EbookBookmark.location == location,
        )
    )
    now = _now_ms()
    if same is not None:
        if note:
            same.note = note
            same.updated_at = now
    else:
        count = db.scalar(
            select(func.count())
            .select_from(EbookBookmark)
            .where(EbookBookmark.account_id == account_id, EbookBookmark.item_id == item_id)
        )
        if count >= MAX_PER_BOOK:
            raise TooMany
        db.add(
            EbookBookmark(
                account_id=account_id,
                item_id=item_id,
                location=location,
                fraction=fraction,
                label=label,
                note=note,
                created_at=now,
                updated_at=now,
            )
        )
    db.commit()
    return ebook(db, account_id, item_id)


def _own(db: Session, account_id: int, item_id: str, bookmark_id: int) -> EbookBookmark | None:
    b = db.get(EbookBookmark, bookmark_id)
    return b if b is not None and b.account_id == account_id and b.item_id == item_id else None


def change_ebook(
    db: Session, account_id: int, item_id: str, bookmark_id: int, note: str
) -> list[dict] | None:
    b = _own(db, account_id, item_id, bookmark_id)
    if b is None:
        return None
    b.note = note
    b.updated_at = _now_ms()
    db.commit()
    return ebook(db, account_id, item_id)


def remove_ebook(db: Session, account_id: int, item_id: str, bookmark_id: int) -> list[dict] | None:
    b = _own(db, account_id, item_id, bookmark_id)
    if b is None:
        return None
    db.delete(b)
    db.commit()
    return ebook(db, account_id, item_id)
