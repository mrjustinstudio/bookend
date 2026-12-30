"""Export my data (STUDIO-GAPS gap 8; MOVING-OVER.md "Leaving"): everything
Bookend keeps about one person, and their own progress and bookmarks from
Audiobookshelf, as JSON, or as one CSV file per list in a zip.

Only that person's things. Never a password, key or sign-in token, not even
scrambled (the sign-in list gives devices and times, not their keys)."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__
from ..models import (
    Account,
    AccountSettings,
    BookSpeed,
    ComicProgress,
    ComicSeriesDirection,
    EbookBookmark,
    ImportRun,
    PersonalCollection,
    PersonalCollectionItem,
    Picture,
    PictureChoice,
    Report,
    SignIn,
    VersionChoice,
)


def _when(seconds: Any) -> str | None:
    """A time Bookend keeps in seconds (or ms, when ``ms``), as ISO 8601 UTC."""
    try:
        value = float(seconds or 0)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    if value > 1e11:  # milliseconds
        value /= 1000
    return datetime.fromtimestamp(value, UTC).isoformat(timespec="seconds")


def _date(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="seconds")


def _json(text: str | None) -> Any:
    try:
        return json.loads(text or "{}")
    except ValueError:
        return {}


def _rows(db: Session, model: Any, account_id: int, *order: Any) -> list:
    return list(db.scalars(select(model).where(model.account_id == account_id).order_by(*order)))


def from_audiobookshelf(me: dict | None) -> dict | None:
    """The person's own progress and bookmarks, from Audiobookshelf's /api/me."""
    if me is None:
        return None
    progress = [
        {
            "item_id": p.get("libraryItemId"),
            "episode_id": p.get("episodeId"),
            "listened_seconds": p.get("currentTime"),
            "how_far": p.get("progress"),
            "ebook_how_far": p.get("ebookProgress"),
            "ebook_place": p.get("ebookLocation") or None,
            "finished": bool(p.get("isFinished")),
            "finished_at": _when(p.get("finishedAt")),
            "updated_at": _when(p.get("lastUpdate")),
        }
        for p in me.get("mediaProgress") or []
        if isinstance(p, dict)
    ]
    bookmarks = [
        {
            "item_id": b.get("libraryItemId"),
            "seconds": b.get("time"),
            "title": b.get("title") or "",
            "made_at": _when(b.get("createdAt")),
        }
        for b in me.get("bookmarks") or []
        if isinstance(b, dict)
    ]
    return {"progress": progress, "bookmarks": bookmarks}


def export_for(db: Session, account: Account, me: dict | None) -> dict:
    """Everything kept about this one person, and nothing about anyone else.
    ``me``: Audiobookshelf's /api/me for them (None when it didn't answer)."""
    aid = account.id
    settings_row = db.get(AccountSettings, aid)
    collections = []
    for c in _rows(db, PersonalCollection, aid, PersonalCollection.id):
        items = db.scalars(
            select(PersonalCollectionItem)
            .where(PersonalCollectionItem.collection_id == c.id)
            .order_by(PersonalCollectionItem.position)
        )
        collections.append(
            {
                "name": c.name,
                "description": c.description,
                "made_at": _when(c.created_at),
                "items": [
                    {"from": "kavita" if i.source == "kavita" else "audiobookshelf", "id": i.item_id}
                    for i in items
                ],
            }
        )
    pictures = {
        p.id: p
        for p in db.scalars(select(Picture).where(Picture.account_id == aid).order_by(Picture.created_at))
    }
    return {
        "app": "Bookend",
        "version": __version__,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "account": {
            "user_name": account.username,
            "type": account.abs_type,
            "made_at": _date(account.created_at),
            "last_sign_in": _date(account.last_login_at),
            "may_save_books": account.can_download,
            "highest_age_rating": account.max_rating,
            "kindle_address": account.kindle_email,
            "language": (_json(account.app_settings) or {}).get("language"),
        },
        "settings": {
            "player": _json(settings_row.player) if settings_row else {},
            "reader": _json(settings_row.reader) if settings_row else {},
        },
        "signed_in_devices": [
            {
                "device": s.device,
                "signed_in_at": _when(s.created_at),
                "last_used_at": _when(s.last_used_at),
                "last_address": s.last_ip,
            }
            for s in _rows(db, SignIn, aid, SignIn.created_at)
        ],
        "audiobookshelf": from_audiobookshelf(me),
        "comic_places": [
            {
                "series_id": r.series_id,
                "series": r.series_name,
                "issue": r.chapter_title,
                "chapter_id": r.chapter_id,
                "page": r.page + 1,
                "pages": r.pages,
                "finished": r.finished,
                "updated_at": _when(r.updated_at),
            }
            for r in _rows(db, ComicProgress, aid, ComicProgress.updated_at)
        ],
        "comic_page_order": [
            {"series_id": r.series_id, "order": r.direction}
            for r in _rows(db, ComicSeriesDirection, aid, ComicSeriesDirection.series_id)
        ],
        "ebook_bookmarks": [
            {
                "item_id": b.item_id,
                "place": b.location,
                "how_far": b.fraction,
                "label": b.label,
                "note": b.note,
                "made_at": _when(b.created_at),
            }
            for b in _rows(db, EbookBookmark, aid, EbookBookmark.created_at)
        ],
        "speeds": [
            {"item_id": s.item_id, "speed": s.speed} for s in _rows(db, BookSpeed, aid, BookSpeed.item_id)
        ],
        "versions_chosen": [
            {"book": v.book_key, "item_id": v.item_id}
            for v in _rows(db, VersionChoice, aid, VersionChoice.book_key)
        ],
        "collections": collections,
        "problems_reported": [
            {
                "item_id": r.item_id,
                "title": r.title,
                "kind": r.kind,
                "note": r.note,
                "status": r.status,
                "reported_at": _when(r.created_at),
            }
            for r in _rows(db, Report, aid, Report.created_at)
        ],
        "pictures_put_up": [
            {"for": p.target, "width": p.width, "height": p.height, "put_up_at": _when(p.created_at)}
            for p in pictures.values()
        ],
        "covers_chosen": [
            {"for": c.target, "picture_put_up_by_you": c.picture_id in pictures}
            for c in _rows(db, PictureChoice, aid, PictureChoice.target)
        ],
        "move_overs": [
            {
                "from": r.source,
                "at": _when(r.created_at),
                "undone_at": _when(r.undone_at),
                "summary": _json(r.summary),
                "didnt_come": _json(r.left) if r.left else [],
            }
            for r in _rows(db, ImportRun, aid, ImportRun.created_at)
        ],
    }


# Each list in the export, as its own CSV file in the zip.
LISTS = (
    "signed_in_devices",
    "comic_places",
    "comic_page_order",
    "ebook_bookmarks",
    "speeds",
    "versions_chosen",
    "problems_reported",
    "pictures_put_up",
    "covers_chosen",
)


def _cell(value: Any) -> str:
    text = "" if value is None else json.dumps(value) if isinstance(value, dict | list) else str(value)
    # A cell starting like a formula would run as one in a spreadsheet.
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _csv(rows: list[dict]) -> str:
    out = io.StringIO()
    if rows:
        heads = list(dict.fromkeys(k for r in rows for k in r))
        w = csv.writer(out)
        w.writerow(heads)
        for r in rows:
            w.writerow([_cell(r.get(h)) for h in heads])
    return out.getvalue()


def as_zip(data: dict) -> bytes:
    """The export as a zip: the whole of it as JSON, and each list as CSV."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bookend-my-data.json", json.dumps(data, indent=2, ensure_ascii=False))
        for name in LISTS:
            z.writestr(f"{name}.csv", _csv(data.get(name) or []))
        abs_part = data.get("audiobookshelf") or {}
        z.writestr("audiobookshelf_progress.csv", _csv(abs_part.get("progress") or []))
        z.writestr("audiobookshelf_bookmarks.csv", _csv(abs_part.get("bookmarks") or []))
        flat = [
            {"collection": c["name"], "from": i["from"], "id": i["id"]}
            for c in data.get("collections") or []
            for i in c["items"]
        ]
        z.writestr("collections.csv", _csv(flat))
    return buf.getvalue()
