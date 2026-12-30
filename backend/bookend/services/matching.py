"""Automatic matching: finding each audiobook on Audible and filling in what
Audiobookshelf (ABS) doesn't know about it, the way Plex's agents do.

For each new audiobook (and, once, for the books already there):

1. Match, when the book has no ASIN. Audible is searched by the title and
   first author, through ABS's own search (``GET /api/search/books``), and
   again by a cleaned title ("Unabridged", "Book 1", the series and the
   subtitle taken off) when that finds nothing good enough. Each result is
   scored out of 100 against the book: title 35, author 25, narrator 15 and
   length 25 (full within 1%, nothing past 10%); an abridged copy loses 20.
   What the book doesn't know (a narrator, say) is left out and the rest
   scaled up to 100. The best result is used only when it reaches the
   threshold (85 to start with) and is 10 or more ahead of any other
   recording; otherwise the book goes on "Needs a look" with the best five.

   Using a result calls ABS's Match with that exact ASIN and both
   "override" switches off, so ABS only fills fields that are empty, and
   adds a cover only to a book that has none. Every field that changed is
   kept, before and after, so Undo can put it back.
2. Chapters, when the book has an ASIN and one chapter or none: Audible's
   list (from Audnexus, through ABS), fitted to the file the way Find
   chapters does. Saved only when the lengths agree within 1%; otherwise
   "Needs a look". The old chapters are kept for Undo.

Only titles, author names and ASINs leave the house: ABS sends them to
Audible and Audnexus. One book is worked on at a time, whoever asks.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import MatchBook, MatchChange, Setting
from ..words import keep, tr
from . import chapters
from .abs import AbsAuthError, AbsClient, AbsError
from .library import cover_url, libraries

log = logging.getLogger(__name__)

# One book at a time: the background queue and the admins' buttons share it.
LOCK = threading.Lock()

REGION = "us"
THRESHOLD = 85
LOWEST, HIGHEST = 70, 100
# How far ahead of any other recording the best result must be.
GAP = 10
# How many results a "Needs a look" card shows.
SHOWN = 5
# Chapters are saved without asking when the lengths agree this closely.
CHAPTERS_PERCENT = 1.0
WEIGHTS = {"title": 35, "author": 25, "narrator": 15, "length": 25}
ABRIDGED_PENALTY = 20
# Too little to go on below this (only the title, say): never automatic.
MIN_KNOWN = 60
# Audible gives lengths in whole minutes.
ROUNDING = 30.0
# Two names this alike are taken for the same person ("A.C. Clarke" and
# "Arthur C. Clarke").
SAME_PERSON = 0.9
HISTORY = 100
LISTED = 200
PAGE = 200
MAX_PAGES = 100

# Settings kept in the settings table.
AUTO, CHAPTERS, LEVEL = "match.auto", "match.chapters", "match.threshold"
# The newest "added" time seen (milliseconds, ABS's clock), and whether the
# one-time look through the books already there has finished.
LAST_ADDED, BACKFILL = "match.last_added", "match.backfill"

FIELD_NAMES = {
    "asin": keep("ASIN"),
    "title": keep("title"),
    "subtitle": keep("subtitle"),
    "authors": keep("author"),
    "narrators": keep("narrators"),
    "series": keep("series"),
    "description": keep("description"),
    "publisher": keep("publisher"),
    "publishedYear": keep("year"),
    "language": keep("language"),
    "genres": keep("genres"),
    "tags": keep("tags"),
    "isbn": keep("ISBN"),
    "explicit": keep("explicit"),
    "abridged": keep("abridged"),
    "cover": keep("cover"),
}


# A book that went to "Needs a look", and why.
LOOK = keep("{reason} It's on the Matching page under Needs a look.")


class MatchProblem(Exception):
    """Something an admin needs to hear about, in plain words."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class AudibleDown(MatchProblem):
    """Audible (or ABS on its way there) didn't answer: try again later."""

    def __init__(self, message: str | None = None):
        super().__init__(message or tr("Audible didn't answer."), 502)


class NotAllowed(MatchProblem):
    """ABS won't let this account change books."""

    def __init__(self, message: str | None = None):
        super().__init__(
            message
            or tr(
                "Audiobookshelf won't let this account change books. In Audiobookshelf, turn on "
                "“Can Update” for it (Settings, then Users)."
            ),
            403,
        )


def _now() -> int:
    return int(time.time())


# --- settings ------------------------------------------------------------------------


def setting(db: Session, key: str, default: str = "") -> str:
    row = db.get(Setting, key)
    return row.value if row is not None else default


def set_setting(db: Session, key: str, value: Any) -> None:
    db.merge(Setting(key=key, value=str(value)))
    db.commit()


def get_settings(db: Session) -> dict:
    """The two switches (both on to start with) and the threshold."""
    try:
        level = int(setting(db, LEVEL, str(THRESHOLD)))
    except ValueError:
        level = THRESHOLD
    return {
        "auto": setting(db, AUTO, "1") == "1",
        "chapters": setting(db, CHAPTERS, "1") == "1",
        "threshold": min(max(level, LOWEST), HIGHEST),
    }


def put_settings(
    db: Session,
    *,
    by: str,
    auto: bool | None = None,
    chapters_on: bool | None = None,
    threshold: int | None = None,
) -> dict:
    if auto is not None:
        db.merge(Setting(key=AUTO, value="1" if auto else "0"))
    if chapters_on is not None:
        db.merge(Setting(key=CHAPTERS, value="1" if chapters_on else "0"))
    if threshold is not None:
        db.merge(Setting(key=LEVEL, value=str(min(max(int(threshold), LOWEST), HIGHEST))))
    db.commit()
    now = get_settings(db)
    log.info(
        "Matching settings changed by %s: auto-match %s, auto-chapters %s, threshold %d",
        by,
        "on" if now["auto"] else "off",
        "on" if now["chapters"] else "off",
        now["threshold"],
    )
    return now


# --- the book ----------------------------------------------------------------------


def _names(people: Any) -> list[str]:
    if isinstance(people, list):
        out = [p.get("name") if isinstance(p, dict) else p for p in people]
        return [str(n).strip() for n in out if isinstance(n, str) and n.strip()]
    if isinstance(people, str):
        return [n.strip() for n in people.split(",") if n.strip()]
    return []


def facts(item: dict) -> dict:
    """What matching needs to know about a book, from ABS's item (whole, or
    the short form its lists use)."""
    media = item.get("media") or {}
    md = media.get("metadata") or {}
    tracks = media.get("tracks") or media.get("audioFiles") or []
    count = (
        len(media["chapters"])
        if isinstance(media.get("chapters"), list)
        else int(media.get("numChapters") or 0)
    )
    return {
        "id": str(item.get("id") or ""),
        "library_id": item.get("libraryId"),
        "book": (item.get("mediaType") or "book") == "book",
        "title": str(md.get("title") or "").strip(),
        "subtitle": str(md.get("subtitle") or "").strip(),
        "authors": _names(md.get("authors")) or _names(md.get("authorName")),
        "narrators": _names(md.get("narrators")) or _names(md.get("narratorName")),
        "duration": float(media.get("duration") or 0),
        "chapters": count,
        "asin": chapters.clean_asin(md.get("asin")) or None,
        "abridged": bool(md.get("abridged")),
        "has_audio": bool(tracks) or int(media.get("numTracks") or 0) > 0,
        "cover": cover_url(item) if item.get("id") else None,
        "added_at": int(item.get("addedAt") or 0),
    }


def needs_work(book: dict, switches: dict) -> bool:
    """Whether matching would do anything to this book with these switches."""
    if not book["book"] or not book["has_audio"] or not book["id"]:
        return False
    if switches.get("auto") and not book["asin"]:
        return True
    return bool(switches.get("chapters") and book["chapters"] <= 1 and book["asin"])


def _shown_book(book: dict) -> dict:
    return {
        "title": book["title"] or "Untitled",
        "subtitle": book["subtitle"] or None,
        "author": ", ".join(book["authors"]) or None,
        "narrator": ", ".join(book["narrators"]) or None,
        "duration": book["duration"],
        "chapters": book["chapters"],
        "asin": book["asin"],
        "cover": book["cover"],
    }


# --- scoring -----------------------------------------------------------------------

_BRACKETS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_SUBTITLE = re.compile(r"\s*(?::| - | – | — )\s*")
_BOOK_NUMBER = re.compile(r"\b(?:book|volume|vol|part|no|number)\.?\s*\d+\b", re.IGNORECASE)
_EDITION = re.compile(r"\b(?:unabridged|abridged)\b", re.IGNORECASE)


def plain(text: Any) -> str:
    """Lower case, no accents or punctuation, single spaces."""
    text = unicodedata.normalize("NFKD", str(text or "").casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^\w\s]|_", " ", text.replace("&", " and "))
    return " ".join(text.split())


# A track or part number on the end, as file names have it ("Imperial Earth
# 1", "Dolphin Island - 001"). Only when it stands apart: "Catch-22" stays.
_TRACK = re.compile(r"(?:\s+-)?\s+\d{1,3}$")


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return 1.0 if a == b else SequenceMatcher(None, a, b).ratio()


def _name_key(name: str) -> str:
    return " ".join(sorted(plain(name).split()))


def _given_names_agree(ours: list[str], theirs: list[str]) -> float:
    """How well two people's first and middle names agree, family name aside.
    An initial stands for any name it starts: "A. C." is "Arthur C.", and so
    is "AC"; a middle name only one side gives costs a little."""
    if ours == theirs:
        return 1.0
    for short, full in ((ours, theirs), (theirs, ours)):
        if all(len(t) <= 2 for t in short) and "".join(short) == "".join(t[0] for t in full):
            return 0.97

    def same(a: str, b: str) -> bool:
        if len(a) == 1 or len(b) == 1:
            return a[0] == b[0]
        return _ratio(a, b) >= 0.85

    if not all(same(a, b) for a, b in zip(ours, theirs, strict=False)):
        return 0.0
    return 0.97 if len(ours) == len(theirs) else 0.92


def name_similarity(a: str, b: str) -> float:
    """How alike two people's names are, 0 to 1. Spelling, accents, full
    stops and order don't matter ("Tolkien, J.R.R." is "J. R. R. Tolkien"),
    and initials count for the names they start ("A.C. Clarke" is "Arthur C.
    Clarke")."""
    ours, theirs = plain(a).split(), plain(b).split()
    if not ours or not theirs:
        return 0.0
    loose = _ratio(" ".join(sorted(ours)), " ".join(sorted(theirs)))
    if _ratio(ours[-1], theirs[-1]) < SAME_PERSON or len(ours) == 1 or len(theirs) == 1:
        return loose
    return max(loose, _given_names_agree(ours[:-1], theirs[:-1]))


def _parts(title: str) -> list[str]:
    """A title's parts between " - " or ":" (series in brackets left out),
    without the ones that are only a number."""
    text = _BRACKETS.sub(" ", str(title or ""))
    parts = [" ".join(p.split()).strip(" ,.;-") for p in _SUBTITLE.split(text)]
    return [p for p in parts if p and not p.isdigit()]


def _tidy(part: str, track: bool = True) -> str:
    text = " ".join(_EDITION.sub(" ", _BOOK_NUMBER.sub(" ", part)).split())
    if track:
        text = _TRACK.sub("", text)
    return " ".join(text.split()).strip(" ,.;-")


def _is_one_of(part: str, people: list[str] | tuple[str, ...]) -> bool:
    return any(name_similarity(part, name) >= SAME_PERSON for name in people)


def clean_title(title: str, authors: list[str] | tuple[str, ...] = (), *, track: bool = True) -> str:
    """The title the way Audible's catalog names the book: without
    "(Unabridged)", "(Book 1)", the series, the subtitle, a track number, or
    the author's name in front, as file names often have it ("A.C. Clarke -
    Dolphin Island - 001" is "Dolphin Island"). Audible's own titles keep a
    number on the end (``track=False``): "Apollo 13" isn't "Apollo 11"."""
    parts = [p for p in _parts(title) if _tidy(p, track)]
    while len(parts) > 1 and _is_one_of(parts[0], authors):
        parts = parts[1:]
    return _tidy(parts[0], track) if parts else ""


def title_similarity(
    title: str,
    subtitle: str | None,
    their_title: str,
    their_subtitle: str | None,
    authors: list[str] | tuple[str, ...] = (),
) -> float:
    """How alike two titles are, 0 to 1, each taken whole and cleaned (see
    clean_title; ``authors`` are names that may stand in front of ours)."""
    ours = {plain(title), plain(clean_title(title)), plain(clean_title(title, authors))}
    if subtitle:
        ours.add(plain(f"{title} {subtitle}"))
    theirs = {plain(their_title), plain(clean_title(their_title, track=False))}
    if their_subtitle:
        theirs.add(plain(f"{their_title} {their_subtitle}"))
    return max((_ratio(a, b) for a in ours for b in theirs if a and b), default=0.0)


def people_similarity(ours: list[str], theirs: str | list | None) -> float:
    them = _names(theirs)
    return max((name_similarity(a, b) for a in ours for b in them), default=0.0)


def _curve(value: float, low: float, high: float) -> float:
    return min(max((value - low) / (high - low), 0.0), 1.0)


def length_points(file_seconds: float, audible_seconds: float) -> float | None:
    """Full marks within 1%, none past 10%; None when a length isn't known."""
    if file_seconds <= 0 or audible_seconds <= 0:
        return None
    off = max(0.0, abs(file_seconds - audible_seconds) - ROUNDING) / audible_seconds * 100
    return WEIGHTS["length"] * _curve(10 - off, 0, 9)


def _says_abridged(title: str) -> bool:
    return bool(re.search(r"\babridged\b", title or "", re.IGNORECASE))


def score(book: dict, row: dict) -> dict:
    """One Audible result, scored out of 100 against the book."""
    parts = {
        "title": WEIGHTS["title"]
        * _curve(
            title_similarity(
                book["title"],
                book["subtitle"],
                row["title"],
                row.get("subtitle"),
                [*book["authors"], *_names(row.get("author"))],
            ),
            0.4,
            1.0,
        )
    }
    if book["authors"] and row.get("author"):
        parts["author"] = WEIGHTS["author"] * _curve(
            people_similarity(book["authors"], row["author"]), 0.6, 0.9
        )
    if book["narrators"] and row.get("narrator"):
        parts["narrator"] = WEIGHTS["narrator"] * _curve(
            people_similarity(book["narrators"], row["narrator"]), 0.6, 0.9
        )
    length = length_points(book["duration"], row.get("length") or 0.0)
    if length is not None:
        parts["length"] = length
    known = sum(WEIGHTS[k] for k in parts)
    total = sum(parts.values()) / known * 100
    if row.get("abridged") and not book["abridged"] and not _says_abridged(book["title"]):
        total -= ABRIDGED_PENALTY
    return {
        **row,
        "score": int(round(min(max(total, 0.0), 100.0))),
        "known": known,
        "parts": {k: int(round(v)) for k, v in parts.items()},
    }


def same_recording(a: dict, b: dict) -> bool:
    """Two Audible listings of one recording (Audible sometimes has two
    ASINs for it): same title, narrator and length."""
    la, lb = a.get("length") or 0, b.get("length") or 0
    return (
        plain(clean_title(a["title"], track=False)) == plain(clean_title(b["title"], track=False))
        and _name_key(a.get("narrator") or "") == _name_key(b.get("narrator") or "")
        and la > 0
        and lb > 0
        and abs(la - lb) <= max(90.0, la * 0.01)
    )


def pick(results: list[dict], threshold: int) -> tuple[dict | None, str]:
    """The result to use without asking, or None and why not."""
    if not results:
        return None, tr("Audible found nothing for this title and author.")
    best = results[0]
    if best["known"] < MIN_KNOWN:
        return (
            None,
            tr("There's too little to compare (no author or length), so it wasn't matched automatically."),
        )
    if best["score"] < threshold:
        return None, tr(
            "Audible's closest is {score} out of 100; automatic matching needs {threshold}.",
            score=best["score"],
            threshold=threshold,
        )
    for other in results[1:]:
        if best["score"] - other["score"] >= GAP:
            break
        if not same_recording(best, other):
            return None, tr(
                "Two Audible books score close ({score} and {other}), so it isn't clear which this is.",
                score=best["score"],
                other=other["score"],
            )
    return best, ""


# --- searching Audible -------------------------------------------------------------


def _ask(abs_: AbsClient, item_id: str, title: str, author: str) -> list:
    try:
        found = abs_.slow(
            "GET", "/api/search/books", provider="audible", title=title[:300], author=author[:200], id=item_id
        )
    except AbsAuthError:
        raise
    except AbsError as e:
        if e.status is None:
            raise AudibleDown(str(e)) from None
        if e.status >= 500:
            raise AudibleDown(tr("Audible's search didn't answer.")) from None
        raise
    return found if isinstance(found, list) else []


def search(
    abs_: AbsClient,
    book: dict,
    *,
    title: str | None = None,
    author: str | None = None,
    enough: int = THRESHOLD,
) -> list[dict]:
    """Audible's results for the book, scored, best first. With no words
    given: the book's own title and first author, then (while nothing is good
    enough) the cleaned title, the cleaned title with only the author's
    family name (Audible's search doesn't know "A.C. Clarke" is "Arthur C.
    Clarke"), and for a book with no author a title like "Author - Title"
    split in two."""
    first_author = book["authors"][0] if book["authors"] else ""
    if title is not None or author is not None:
        tries = [
            (
                (title if title is not None else book["title"]).strip(),
                (first_author if author is None else author).strip(),
            )
        ]
    else:
        cleaned = clean_title(book["title"], book["authors"])
        tries = [(book["title"].strip(), first_author), (cleaned, first_author)]
        # "Arthur C. Clarke" or "Clarke, Arthur C.": the family name, if there's more to the name.
        written = first_author.split(",")[0] if "," in first_author else first_author
        family = plain(written).split()[-1:] if written else []
        if family and len(family[0]) > 1 and family[0] != plain(first_author):
            tries.append((cleaned, family[0]))
        parts = [p for p in _parts(book["title"]) if _tidy(p)]
        if not book["authors"] and len(parts) > 1:
            tries.append((_tidy(parts[1]), parts[0]))
    asked: set[tuple[str, str]] = set()
    found: dict[str, dict] = {}
    for words, who in tries:
        key = (plain(words), plain(who))
        if not key[0] or key in asked:
            continue
        if asked and found and max(r["score"] for r in found.values()) >= enough:
            break
        asked.add(key)
        for result in _ask(abs_, book["id"], words, who):
            row = chapters.result_row(result, book["duration"]) if isinstance(result, dict) else None
            if row and row["asin"] not in found:
                found[row["asin"]] = score(book, row)
    return sorted(
        found.values(),
        key=lambda r: (-r["score"], abs(r["percent_off"]) if r["percent_off"] is not None else 1e9),
    )


def shown_result(result: dict) -> dict:
    return {k: v for k, v in result.items() if k != "known"}


# --- Needs a look, and skipped books ----------------------------------------------


def _look(db: Session, book: dict, kind: str, reason: str, extra: dict) -> None:
    row = db.get(MatchBook, book["id"]) or MatchBook(item_id=book["id"])
    row.title = (book["title"] or "Untitled")[:300]
    row.author = ", ".join(book["authors"])[:200] or None
    row.state, row.kind, row.reason = "look", kind, reason[:300]
    row.detail = json.dumps({"book": _shown_book(book), **extra})
    row.updated_at = _now()
    row.skipped_by = None
    db.merge(row)
    db.commit()
    log.info("Needs a look (%s): %s: %s", kind, row.title, reason)


def _done(db: Session, item_id: str) -> None:
    row = db.get(MatchBook, item_id)
    if row is not None:
        db.delete(row)
        db.commit()


def _skip(db: Session, item_id: str, title: str, author: str | None, by: str) -> None:
    row = db.get(MatchBook, item_id) or MatchBook(item_id=item_id, title=title[:300], author=author)
    row.state, row.skipped_by, row.updated_at = "skipped", by, _now()
    db.merge(row)
    db.commit()


def skip(db: Session, item_id: str, *, by: str) -> None:
    """None of these: leave the book alone from now on."""
    row = db.get(MatchBook, item_id)
    if row is None:
        raise MatchProblem(tr("That book isn't waiting for a look."), 404)
    _skip(db, item_id, row.title, row.author, by)
    log.info("%s skipped %s for matching", by, row.title)


def look_again(db: Session, item_id: str, *, by: str) -> None:
    """Undo a skip: matching may look at the book again."""
    row = db.get(MatchBook, item_id)
    if row is None or row.state != "skipped":
        raise MatchProblem(tr("That book isn't skipped."), 404)
    db.delete(row)
    db.commit()
    log.info("%s let matching look at %s again", by, row.title)


def chapters_saved(db: Session, item_id: str, *, asin_saved: bool) -> None:
    """Find chapters saved this book's chapters (and maybe its ASIN), so a
    "Needs a look" about them is settled."""
    row = db.get(MatchBook, item_id)
    if row is not None and row.state == "look" and (row.kind == "chapters" or asin_saved):
        db.delete(row)
        db.commit()


# --- matching one book -------------------------------------------------------------


def snapshot(item: dict) -> dict:
    """The book's details as Match may fill them, to compare and undo."""
    media = item.get("media") or {}
    md = media.get("metadata") or {}
    return {
        "title": md.get("title"),
        "subtitle": md.get("subtitle"),
        "description": md.get("description"),
        "publisher": md.get("publisher"),
        "publishedYear": md.get("publishedYear"),
        "language": md.get("language"),
        "isbn": md.get("isbn"),
        "asin": md.get("asin"),
        "explicit": bool(md.get("explicit")),
        "abridged": bool(md.get("abridged")),
        "narrators": [n for n in md.get("narrators") or [] if isinstance(n, str)],
        "genres": [g for g in md.get("genres") or [] if isinstance(g, str)],
        "tags": [t for t in media.get("tags") or [] if isinstance(t, str)],
        "authors": _names(md.get("authors")),
        "series": [
            {"name": s.get("name"), "sequence": s.get("sequence")}
            for s in md.get("series") or []
            if isinstance(s, dict) and s.get("name")
        ],
        "cover": bool(media.get("coverPath")),
    }


def _changed_names(fields: dict) -> str:
    names = [FIELD_NAMES.get(k, k) for k in FIELD_NAMES if k in fields]
    return ", ".join(names)


def _write(abs_: AbsClient, method: str, path: str, body: dict | None = None) -> Any:
    try:
        if method == "PATCH":
            return abs_.patch(path, body or {})
        return abs_.delete(path)
    except AbsAuthError:
        raise
    except AbsError as e:
        if e.status == 403:
            raise NotAllowed() from None
        raise


def _restore(abs_: AbsClient, item_id: str, fields: dict) -> list[str]:
    """Put back the fields a match filled. A field changed again since is
    left as it is; their names come back."""
    now = snapshot(abs_.get(f"/api/items/{item_id}", expanded=1) or {})
    metadata: dict[str, Any] = {}
    body: dict[str, Any] = {}
    kept: list[str] = []
    remove_cover = False
    for key, pair in fields.items():
        before, after = pair
        if now.get(key) != after:
            kept.append(key)
            continue
        if key == "cover":
            remove_cover = bool(after) and not before
        elif key == "authors":
            metadata["authors"] = [{"name": n} for n in before]
        elif key == "series":
            metadata["series"] = [dict(s) for s in before]
        elif key == "tags":
            body["tags"] = before
        else:
            metadata[key] = before
    if metadata:
        body["metadata"] = metadata
    if body:
        _write(abs_, "PATCH", f"/api/items/{item_id}/media", body)
    if remove_cover:
        _write(abs_, "DELETE", f"/api/items/{item_id}/cover")
    return kept


def apply_match(
    db: Session, abs_: AbsClient, item: dict, asin: str, *, by: str, score_: int | None, name: str | None
) -> tuple[MatchChange, dict]:
    """ABS's Match with this exact ASIN, filling only empty fields. What
    changed is kept for Undo."""
    book = facts(item)
    before = snapshot(item)
    body = {"provider": "audible", "asin": asin, "overrideDetails": False, "overrideCover": False}
    try:
        answer = abs_.slow("POST", f"/api/items/{book['id']}/match", body=body) or {}
    except AbsAuthError:
        raise
    except AbsError as e:
        if e.status == 403:
            raise NotAllowed() from None
        if e.status is None or e.status >= 500:
            raise AudibleDown(tr("Audiobookshelf couldn't reach Audible to match the book.")) from None
        raise
    if answer.get("warning"):
        raise MatchProblem(tr("Audible didn't find {asin}.", asin=asin), 404)
    after_item = answer.get("libraryItem")
    if not isinstance(after_item, dict):
        after_item = abs_.get(f"/api/items/{book['id']}", expanded=1) or {}
    after = snapshot(after_item)
    changed = {k: [before[k], after[k]] for k in before if before[k] != after[k]}
    if chapters.clean_asin(after["asin"]) != asin:
        if changed:
            _restore(abs_, book["id"], changed)
        raise MatchProblem(
            tr(
                "Audiobookshelf matched a different book than {asin}, so that was put back as it was.",
                asin=asin,
            ),
            409,
        )
    filled = _changed_names(changed)
    change = MatchChange(
        item_id=book["id"],
        title=(after["title"] or book["title"] or "Untitled")[:300],
        kind="match",
        by=by,
        at=_now(),
        asin=asin,
        score=score_,
        summary=(f"Matched to Audible's “{name}” ({asin})" if name else f"Matched to {asin}")[:220]
        + (f". Filled in: {filled}." if filled else "."),
        undo=json.dumps({"fields": changed}),
    )
    db.add(change)
    db.commit()
    log.info(
        "Matched %s to %s (score %s) by %s; filled %s",
        book["id"],
        asin,
        score_,
        by or "Bookend",
        filled or "nothing",
    )
    return change, after_item


def add_chapters(db: Session, abs_: AbsClient, item_id: str, *, by: str) -> dict:
    """Audible's chapters for a book with one chapter or none, saved only
    when the lengths agree within 1%."""
    item = abs_.get(f"/api/items/{item_id}", expanded=1) or {}
    book = facts(item)
    if book["chapters"] > 1:
        return {"outcome": "has", "message": tr("It has {count} chapters already.", count=book["chapters"])}
    if not book["asin"]:
        return {
            "outcome": "no_asin",
            "message": tr("It has no ASIN, so Audible's chapters can't be looked up."),
        }
    try:
        shown = chapters.preview(abs_, item_id, book["asin"], REGION)
    except chapters.ChapterProblem as e:
        raise MatchProblem(str(e), e.status) from None
    except AbsAuthError:
        raise
    except AbsError as e:
        if e.status is None or e.status >= 500:
            raise AudibleDown(tr("Audnexus didn't answer about the chapters.")) from None
        raise
    audible = shown["audible"]
    if audible is None:
        reason = shown["problem"] or tr("Audible has no chapter list for this book.")
        _look(db, book, "chapters", reason, {"asin": book["asin"]})
        return {"outcome": "look", "message": reason}
    way_key = audible["suggested"]
    way = audible["ways"][way_key]
    off = way["percent_off"]
    if off is None or abs(off) > CHAPTERS_PERCENT:
        if off is None:
            reason = tr("Audible doesn't know how long its recording is, so the chapters may not line up.")
        elif off > 0:
            reason = tr(
                "The file is {percent}% longer than Audible's recording, so its chapters may not line up.",
                percent=abs(off),
            )
        else:
            reason = tr(
                "The file is {percent}% shorter than Audible's recording, so its chapters may not line up.",
                percent=abs(off),
            )
        _look(
            db,
            book,
            "chapters",
            reason,
            {
                "asin": book["asin"],
                "found": audible["found"],
                "length": audible["length"],
                "percent_off": off,
            },
        )
        return {"outcome": "look", "message": reason}
    old = [
        {
            "title": str(c.get("title") or "").strip() or f"Chapter {n + 1}",
            "start": float(c.get("start") or 0),
            "end": float(c.get("end") or 0),
        }
        for n, c in enumerate((item.get("media") or {}).get("chapters") or [])
        if isinstance(c, dict)
    ]
    try:
        chapters.write(abs_, item_id, way["chapters"])
    except chapters.ChapterProblem as e:
        if e.status == 403:
            raise NotAllowed() from None
        raise MatchProblem(str(e), e.status) from None
    count = len(way["chapters"])
    summary = f"Added {count} chapters from Audible ({book['asin']})"
    if way_key == "no_intro":
        summary += ", moved to fit a copy without Audible's intro"
    summary += f"; the lengths are {abs(off)}% apart."
    db.add(
        MatchChange(
            item_id=item_id,
            title=(book["title"] or "Untitled")[:300],
            kind="chapters",
            by=by,
            at=_now(),
            asin=book["asin"],
            summary=summary[:300],
            undo=json.dumps(
                {"chapters": old, "saved": [[round(c["start"], 1), c["title"]] for c in way["chapters"]]}
            ),
        )
    )
    db.commit()
    log.info("Added %d chapters to %s (%s) by %s", count, item_id, book["asin"], by or "Bookend")
    return {"outcome": "added", "message": tr("Added {count} chapters from Audible.", count=count)}


def process(
    db: Session,
    abs_: AbsClient,
    item_id: str,
    *,
    by: str = "",
    ignore_switches: bool = False,
    ignore_skip: bool = False,
) -> dict:
    """Match one book and add its chapters, as far as the switches allow
    (or all of it, for an admin's button). Returns the outcome in words."""
    with LOCK:
        return _process(db, abs_, item_id, by=by, ignore_switches=ignore_switches, ignore_skip=ignore_skip)


def _process(
    db: Session, abs_: AbsClient, item_id: str, *, by: str, ignore_switches: bool, ignore_skip: bool
) -> dict:
    switches = {"auto": True, "chapters": True} if ignore_switches else get_settings(db)
    threshold = get_settings(db)["threshold"]
    item = abs_.get(f"/api/items/{item_id}", expanded=1) or {}
    book = facts(item)
    if not book["book"] or not book["has_audio"]:
        return {"outcome": "skip", "message": tr("This isn't an audiobook, so there's nothing to match.")}
    row = db.get(MatchBook, item_id)
    if row is not None and row.state == "skipped" and not ignore_skip:
        return {"outcome": "skip", "message": tr("Skipped: an admin chose “None of these” for this book.")}
    said: list[str] = []
    if switches["auto"] and not book["asin"]:
        results = search(abs_, book, enough=threshold)
        best, reason = pick(results, threshold)
        if best is None:
            _look(db, book, "match", reason, {"results": [shown_result(r) for r in results[:SHOWN]]})
            return {"outcome": "look", "message": tr(LOOK, reason=reason)}
        try:
            _, item = apply_match(
                db, abs_, item, best["asin"], by=by, score_=best["score"], name=best["title"]
            )
        except (AudibleDown, NotAllowed):
            raise
        except MatchProblem as e:
            _look(db, book, "match", str(e), {"results": [shown_result(r) for r in results[:SHOWN]]})
            return {"outcome": "look", "message": tr(LOOK, reason=e)}
        book = facts(item)
        said.append(
            tr(
                "Matched to Audible's “{title}” ({asin}, score {score}).",
                title=best["title"],
                asin=best["asin"],
                score=best["score"],
            )
        )
    if switches["chapters"] and book["chapters"] <= 1 and book["asin"]:
        try:
            done = add_chapters(db, abs_, item_id, by=by)
        except (AudibleDown, NotAllowed):
            raise
        except MatchProblem as e:
            _look(db, book, "chapters", str(e), {"asin": book["asin"]})
            done = {"outcome": "look", "message": str(e)}
        if done["outcome"] == "look":
            said.append(tr(LOOK, reason=done["message"]))
            return {"outcome": "look", "message": " ".join(said)}
        if done["outcome"] == "added":
            said.append(done["message"])
    _done(db, item_id)
    if said:
        return {"outcome": "done", "message": " ".join(said)}
    if book["asin"]:
        return {
            "outcome": "nothing",
            "message": tr(
                "Nothing to do: it has an ASIN ({asin}) and {count} chapters.",
                asin=book["asin"],
                count=book["chapters"],
            ),
        }
    return {"outcome": "nothing", "message": tr("Nothing to do with the switches as they are.")}


def use(db: Session, abs_: AbsClient, item_id: str, asin: str, *, by: str) -> dict:
    """An admin's pick from "Needs a look": match to this ASIN, then add
    chapters when the book has none."""
    asin = chapters.clean_asin(asin)
    with LOCK:
        item = abs_.get(f"/api/items/{item_id}", expanded=1) or {}
        book = facts(item)
        if not book["has_audio"]:
            raise MatchProblem(tr("This isn't an audiobook."), 409)
        if book["asin"]:
            raise MatchProblem(tr("This book already has an ASIN ({asin}).", asin=book["asin"]), 409)
        row = db.get(MatchBook, item_id)
        results = (json.loads(row.detail or "{}").get("results") or []) if row is not None else []
        chosen = next((r for r in results if r.get("asin") == asin), {})
        _, item = apply_match(
            db, abs_, item, asin, by=by, score_=chosen.get("score"), name=chosen.get("title")
        )
        said = [tr("Matched to {asin}.", asin=asin)]
        book = facts(item)
        if book["chapters"] <= 1:
            try:
                done = add_chapters(db, abs_, item_id, by=by)
            except (AudibleDown, NotAllowed):
                raise
            except MatchProblem as e:
                _look(db, book, "chapters", str(e), {"asin": book["asin"]})
                done = {"outcome": "look", "message": str(e)}
            if done["outcome"] == "look":
                return {
                    "outcome": "look",
                    "message": tr("Matched to {asin}. {message}", asin=asin, message=done["message"]),
                }
            if done["outcome"] == "added":
                said.append(done["message"])
        _done(db, item_id)
        return {"outcome": "done", "message": " ".join(said)}


def undo(db: Session, abs_: AbsClient, change_id: int, *, by: str) -> dict:
    """Put a change back, then leave the book alone from now on (it's on
    the Skipped list, where "Look again" lets matching back in)."""
    with LOCK:
        change = db.get(MatchChange, change_id)
        if change is None:
            raise MatchProblem(tr("There's no such change."), 404)
        if change.undone_at:
            raise MatchProblem(tr("That was undone already."), 409)
        data = json.loads(change.undo or "{}")
        said = [tr("Undone.")]
        if change.kind == "match":
            kept = _restore(abs_, change.item_id, data.get("fields") or {})
            if kept:
                names = ", ".join(tr(FIELD_NAMES[k]) if k in FIELD_NAMES else k for k in kept)
                said.append(
                    tr("Left as they are, because they were changed after matching: {names}.", names=names)
                )
        else:
            item = abs_.get(f"/api/items/{change.item_id}", expanded=1) or {}
            now = [
                [round(float(c.get("start") or 0), 1), c.get("title")]
                for c in (item.get("media") or {}).get("chapters") or []
                if isinstance(c, dict)
            ]
            if data.get("saved") is not None and now != data["saved"]:
                raise MatchProblem(
                    tr("The chapters were changed after Bookend added them, so they were left as they are."),
                    409,
                )
            try:
                chapters.write(abs_, change.item_id, data.get("chapters") or [])
            except chapters.ChapterProblem as e:
                if e.status == 403:
                    raise NotAllowed() from None
                raise MatchProblem(str(e), e.status) from None
        change.undone_at, change.undone_by = _now(), by
        db.commit()
        row = db.get(MatchBook, change.item_id)
        if row is None or row.state != "skipped":
            _skip(db, change.item_id, change.title, None, by)
        log.info("%s undid %s on %s (change %d)", by, change.kind, change.item_id, change.id)
        said.append(tr("Automatic matching will leave this book alone (see Skipped)."))
        return {"message": " ".join(said)}


# --- lists for the background queue -------------------------------------------------


def _book_items(abs_: AbsClient):
    """Every item in every book library, newest first, a page at a time."""
    for library in libraries(abs_):
        for page in range(MAX_PAGES):
            data = (
                abs_.get(
                    f"/api/libraries/{library['id']}/items",
                    minified=1,
                    limit=PAGE,
                    page=page,
                    sort="addedAt",
                    desc=1,
                )
                or {}
            )
            results = data.get("results") or []
            yield from results
            if len(results) < PAGE or (page + 1) * PAGE >= int(data.get("total") or 0):
                break


def _waiting(db: Session, *, again: bool) -> set[str]:
    """Books the queue leaves out: skipped ones, and (unless an admin asks
    for everything again) ones already waiting for a look."""
    states = ("skipped",) if again else ("skipped", "look")
    return set(db.scalars(select(MatchBook.item_id).where(MatchBook.state.in_(states))))


def backlog(abs_: AbsClient, db: Session, *, again: bool = False) -> tuple[list[str], int]:
    """Every audiobook matching would change, and the newest "added" time.
    ``again`` (Match everything now) ignores the switches and looks at the
    books waiting for a look too."""
    switches = {"auto": True, "chapters": True} if again else get_settings(db)
    leave = _waiting(db, again=again)
    ids: list[str] = []
    newest = 0
    for item in _book_items(abs_):
        book = facts(item)
        newest = max(newest, book["added_at"])
        if book["id"] not in leave and needs_work(book, switches):
            ids.append(book["id"])
    return ids, newest


def added_since(abs_: AbsClient, db: Session, since: int) -> tuple[list[str], int]:
    """Audiobooks added after ``since`` (ABS's milliseconds) that need work:
    the books Bookend missed while it wasn't listening."""
    switches = get_settings(db)
    leave = _waiting(db, again=False)
    ids: list[str] = []
    newest = since
    for library in libraries(abs_):
        for page in range(MAX_PAGES):
            data = (
                abs_.get(
                    f"/api/libraries/{library['id']}/items",
                    minified=1,
                    limit=50,
                    page=page,
                    sort="addedAt",
                    desc=1,
                )
                or {}
            )
            results = data.get("results") or []
            older = False
            for item in results:
                book = facts(item)
                if book["added_at"] <= since:
                    older = True
                    break
                newest = max(newest, book["added_at"])
                if book["id"] not in leave and needs_work(book, switches):
                    ids.append(book["id"])
            if older or len(results) < 50 or (page + 1) * 50 >= int(data.get("total") or 0):
                break
    return ids, newest


# --- the Matching page --------------------------------------------------------------


def _book_out(row: MatchBook) -> dict:
    try:
        detail = json.loads(row.detail or "{}")
    except ValueError:
        detail = {}
    return {
        "item_id": row.item_id,
        "title": row.title,
        "author": row.author,
        "state": row.state,
        "kind": row.kind,
        "reason": row.reason,
        "updated_at": row.updated_at,
        "skipped_by": row.skipped_by,
        "book": detail.get("book"),
        "results": detail.get("results") or [],
        "chapters": {k: detail.get(k) for k in ("asin", "found", "length", "percent_off")}
        if row.kind == "chapters"
        else None,
    }


def _change_out(c: MatchChange) -> dict:
    return {
        "id": c.id,
        "item_id": c.item_id,
        "title": c.title,
        "kind": c.kind,
        "by": c.by or None,
        "at": c.at,
        "asin": c.asin,
        "score": c.score,
        "summary": c.summary,
        "undone_at": c.undone_at,
        "undone_by": c.undone_by,
    }


def summary(db: Session) -> dict:
    def count(query) -> int:
        return int(db.scalar(query) or 0)

    kept = MatchChange.undone_at.is_(None)
    looks = db.scalars(
        select(MatchBook).where(MatchBook.state == "look").order_by(MatchBook.updated_at.desc()).limit(LISTED)
    )
    skipped = db.scalars(
        select(MatchBook)
        .where(MatchBook.state == "skipped")
        .order_by(MatchBook.updated_at.desc())
        .limit(LISTED)
    )
    history = db.scalars(
        select(MatchChange).order_by(MatchChange.at.desc(), MatchChange.id.desc()).limit(HISTORY)
    )
    return {
        "counts": {
            "matched": count(
                select(func.count()).select_from(MatchChange).where(MatchChange.kind == "match", kept)
            ),
            "chapters": count(
                select(func.count()).select_from(MatchChange).where(MatchChange.kind == "chapters", kept)
            ),
            "look": count(select(func.count()).select_from(MatchBook).where(MatchBook.state == "look")),
            "skipped": count(select(func.count()).select_from(MatchBook).where(MatchBook.state == "skipped")),
        },
        "look": [_book_out(r) for r in looks],
        "skipped": [_book_out(r) for r in skipped],
        "history": [_change_out(c) for c in history],
    }
