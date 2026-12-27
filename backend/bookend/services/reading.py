"""Reading ebooks from Audiobookshelf: which formats Bookend's reader opens,
and the reading place, which ABS keeps with the person's progress so any
device (and ABS's own app) picks it up.
"""

from __future__ import annotations

from typing import Any

from .abs import AbsClient, AbsError

# What the reader on the web and in the phone app opens. ABS also holds CBR
# comics, which need an unrar step; comics come from Kavita instead.
READABLE = {"epub", "mobi", "azw3", "azw", "fb2", "cbz", "pdf"}


def readable(fmt: str | None) -> bool:
    return (fmt or "").lower() in READABLE


def place(abs_: AbsClient, item_id: str) -> dict:
    """Where the person is in this ebook, as ABS has it now."""
    try:
        p = abs_.get(f"/api/me/progress/{item_id}")
    except AbsError as e:
        if e.status != 404:
            raise
        p = None
    p = p or {}
    return {
        "location": p.get("ebookLocation") or None,
        "fraction": float(p.get("ebookProgress") or 0),
        "finished": bool(p.get("isFinished")),
        "last_update": p.get("lastUpdate"),
    }


def save_place(abs_: AbsClient, item_id: str, location: str, fraction: float) -> None:
    body: dict[str, Any] = {"ebookLocation": location, "ebookProgress": round(fraction, 4)}
    abs_.patch(f"/api/me/progress/{item_id}", body)
