"""Chapters for audiobooks that have none (admins only).

Audiobookshelf (ABS) finds chapters when it scans a book: marks inside the
file, OverDrive's markers, or one per file. A book that is one file with no
marks has none, so Bookend shows it as one long chapter.

ABS can ask Audnexus, a free community service, for Audible's chapter list
by the book's ASIN (``GET /api/search/chapters``). Only the ASIN and region
leave the house. Bookend shows that list first, fitted to the file, with
both lengths side by side; nothing changes until an admin presses "Save
chapters", which sends the list to ABS (``POST /api/items/:id/chapters``),
so every app sees it.

A book with no ASIN is looked for on Audible by title and author, through
ABS's own book search (``GET /api/search/books?provider=audible``, the one
its Match button uses). The admin picks the right match; the closest in
length is picked to start with. Its ASIN can be saved on the book too
(``PATCH /api/items/:id/media``), but only when the admin ticks that and
saves.

Everything runs as the signed-in admin, so ABS records the change as theirs
and its own "can update" permission applies.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from ..words import tr
from .abs import AbsAuthError, AbsClient, AbsError
from .library import cover_url, libraries

log = logging.getLogger(__name__)

ASIN = re.compile(r"^[A-Z0-9]{10}$")
# Audible's stores that Audnexus knows.
REGIONS = ("us", "ca", "uk", "au", "fr", "de", "jp", "it", "in", "es")
# Lengths further apart than this are worth a warning before saving.
WARN_PERCENT = 1.0
# How many books ABS is asked for at a time, and at most how many pages.
PAGE = 500
MAX_PAGES = 40
MAX_TITLE = 200
# Audible's search answers with 10 at most.
MAX_MATCHES = 10
# Audible's cover pictures, passed through Bookend so pages load pictures
# only from Bookend. Only this one address shape is fetched.
COVER_HOST = "https://m.media-amazon.com/images/I/"
COVER_NAME = r"[A-Za-z0-9._+-]{1,120}\.(?:jpg|jpeg|png)"
COVER_URL = re.compile(r"^" + re.escape(COVER_HOST) + "(" + COVER_NAME + r")$")
COVER_TYPES = ("image/jpeg", "image/png", "image/webp")
MAX_COVER_BYTES = 3_000_000


class ChapterProblem(Exception):
    """Something the admin needs to hear about, in plain words."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def clean_asin(value: str | None) -> str:
    return (value or "").strip().upper()


# --- which books ---------------------------------------------------------------


def _missing_row(item: dict, library: dict) -> dict | None:
    media = item.get("media") or {}
    if not item.get("id") or int(media.get("numTracks") or 0) < 1:
        return None
    count = int(media.get("numChapters") or 0)
    if count > 1:
        return None
    metadata = media.get("metadata") or {}
    return {
        "id": item["id"],
        "library_id": library["id"],
        "library": library["name"],
        "title": metadata.get("title") or "Untitled",
        "author": metadata.get("authorName") or None,
        "duration": float(media.get("duration") or 0),
        "chapters": count,
        "files": int(media.get("numAudioFiles") or media.get("numTracks") or 0),
        "asin": clean_asin(metadata.get("asin")) or None,
        "cover": cover_url(item),
    }


def missing(abs_: AbsClient) -> dict:
    """Audiobooks with one chapter or none, in every book library."""
    books: list[dict] = []
    checked = 0
    for library in libraries(abs_):
        for page in range(MAX_PAGES):
            data = (
                abs_.get(
                    f"/api/libraries/{library['id']}/items",
                    minified=1,
                    limit=PAGE,
                    page=page,
                    sort="media.metadata.title",
                )
                or {}
            )
            results = data.get("results") or []
            for item in results:
                if int((item.get("media") or {}).get("numTracks") or 0) > 0:
                    checked += 1
                row = _missing_row(item, library)
                if row:
                    books.append(row)
            if len(results) < PAGE or (page + 1) * PAGE >= int(data.get("total") or 0):
                break
    return {"books": books, "checked": checked}


# --- the book as it is now -----------------------------------------------------


def _file_types(media: dict) -> list[str]:
    kinds = []
    for f in media.get("audioFiles") or media.get("tracks") or []:
        meta = f.get("metadata") or {}
        ext = (meta.get("ext") or "").lstrip(".") or (meta.get("filename") or "").rpartition(".")[2]
        ext = ext.lower()
        if ext and ext not in kinds:
            kinds.append(ext)
    return kinds


def book_now(abs_: AbsClient, item_id: str) -> dict:
    item = abs_.get(f"/api/items/{item_id}", expanded=1) or {}
    media = item.get("media") or {}
    metadata = media.get("metadata") or {}
    tracks = media.get("tracks") or []
    files = media.get("audioFiles") or tracks
    authors = [a.get("name") for a in metadata.get("authors") or [] if isinstance(a, dict) and a.get("name")]
    if not authors and metadata.get("authorName"):
        authors = [str(metadata["authorName"]).split(",")[0].strip()]
    return {
        "id": item.get("id") or item_id,
        "title": metadata.get("title") or "Untitled",
        # The first author: Audible's search finds books by one name best.
        "author": authors[0] if authors else None,
        "duration": float(media.get("duration") or 0),
        "chapters": len(media.get("chapters") or []),
        "files": len(files),
        "file_types": _file_types(media),
        "asin": clean_asin(metadata.get("asin")) or None,
        "has_audio": bool(tracks or files),
    }


# --- Audible's list, fitted to the file ----------------------------------------


def _seconds(ms: Any, sec: Any = None) -> float:
    try:
        if ms is not None:
            return float(ms) / 1000
        if sec is not None:
            return float(sec)
    except (TypeError, ValueError):
        pass
    return 0.0


def _audible(data: Any) -> dict:
    """Audnexus's answer, as passed on by ABS, in Bookend's words."""
    if not isinstance(data, dict):
        raise ChapterProblem(tr("Audiobookshelf sent something Bookend didn't expect."), 502)
    error = str(data.get("error") or "")
    if error == "Invalid ASIN":
        raise ChapterProblem(tr("That ASIN isn't right: it's 10 letters and numbers, like B08G9PRS1K."), 422)
    if error == "Invalid region":
        raise ChapterProblem(tr("Audible doesn't have that region."), 422)
    if error:
        raise ChapterProblem(
            tr(
                "Audible's chapters weren't found for that ASIN in that region. "
                "Check the ASIN, try another region, or match the book in Audiobookshelf."
            ),
            404,
        )
    chapters = []
    for c in data.get("chapters") or []:
        if not isinstance(c, dict):
            continue
        chapters.append(
            {
                "title": str(c.get("title") or "").strip(),
                "start": _seconds(c.get("startOffsetMs"), c.get("startOffsetSec")),
            }
        )
    chapters.sort(key=lambda c: c["start"])
    if not chapters:
        raise ChapterProblem(tr("Audible's list for that ASIN has no chapters."), 404)
    length = _seconds(data.get("runtimeLengthMs"), data.get("runtimeLengthSec"))
    return {
        "chapters": chapters,
        "length": length,
        "intro": _seconds(data.get("brandIntroDurationMs")),
        "outro": _seconds(data.get("brandOutroDurationMs")),
        "accurate": bool(data.get("isAccurate")),
    }


def fit(chapters: list[dict], duration: float, shift: float = 0.0) -> list[dict]:
    """Audible's chapters as marks for this file: moved earlier by ``shift``
    seconds (when the file has no "This is Audible" intro), the first at the
    very start, none past the end, and the last one running to the end."""
    out: list[dict] = []
    for n, c in enumerate(chapters):
        start = 0.0 if n == 0 else round(max(0.0, c["start"] - shift), 3)
        if out and (start <= out[-1]["start"] or start >= duration - 0.5):
            continue  # squeezed out by the shift, or past the end of this file
        title = c["title"][:MAX_TITLE] or f"Chapter {len(out) + 1}"
        out.append({"title": title, "start": start})
    for n, c in enumerate(out):
        c["end"] = out[n + 1]["start"] if n + 1 < len(out) else round(duration, 3)
    return out


def _percent_off(file_length: float, expected: float) -> float | None:
    if expected <= 0:
        return None
    return round((file_length - expected) / expected * 100, 2)


def _ask_audible(abs_: AbsClient, asin: str, region: str) -> dict:
    if not ASIN.match(asin):
        raise ChapterProblem(tr("That ASIN isn't right: it's 10 letters and numbers, like B08G9PRS1K."), 422)
    if region not in REGIONS:
        raise ChapterProblem(tr("Audible doesn't have that region."), 422)
    return _audible(abs_.get("/api/search/chapters", asin=asin, region=region))


def preview(abs_: AbsClient, item_id: str, asin: str | None = None, region: str = "us") -> dict:
    """The book now, and Audible's chapters fitted to it two ways: as they
    are, and moved earlier for a copy without Audible's intro. Nothing is
    saved."""
    book = book_now(abs_, item_id)
    if not book["has_audio"]:
        raise ChapterProblem(tr("This book has no audio, so it has no chapters to find."), 409)
    asin = clean_asin(asin) or book["asin"] or ""
    out: dict[str, Any] = {
        "book": book,
        "asin": asin or None,
        "region": region,
        "audible": None,
        # Why there's no list, when Audible had none (the page still shows
        # the book and the ASIN that was tried).
        "problem": None,
        "problem_status": None,
    }
    if not asin:
        return out  # the page asks for one
    try:
        found = _ask_audible(abs_, asin, region)
    except ChapterProblem as e:
        out["problem"], out["problem_status"] = str(e), e.status
        return out
    duration = book["duration"]
    if duration <= 0:
        raise ChapterProblem(
            tr("Audiobookshelf doesn't know how long this book is yet. Scan it there first."), 409
        )
    as_is = fit(found["chapters"], duration)
    ways = {
        "as_is": {
            "chapters": as_is,
            "percent_off": _percent_off(duration, found["length"]),
        }
    }
    if found["intro"] > 0:
        ways["no_intro"] = {
            "chapters": fit(found["chapters"], duration, found["intro"]),
            "percent_off": _percent_off(duration, found["length"] - found["intro"] - found["outro"]),
        }
    best = min(ways, key=lambda k: abs(ways[k]["percent_off"] if ways[k]["percent_off"] is not None else 1e9))
    out["audible"] = {
        "length": found["length"],
        "intro": found["intro"],
        "outro": found["outro"],
        "accurate": found["accurate"],
        "found": len(found["chapters"]),
        "ways": ways,
        "suggested": best,
        "warn_percent": WARN_PERCENT,
    }
    return out


# --- finding the ASIN ------------------------------------------------------------


def _provider(region: str) -> str:
    """ABS's name for an Audible store in its book search."""
    return "audible" if region == "us" else f"audible.{region}"


def _cover_link(url: Any) -> str | None:
    found = COVER_URL.match(str(url or ""))
    return f"/api/admin/chapters/covers/{found.group(1)}" if found else None


def _text(value: Any, limit: int = MAX_TITLE) -> str | None:
    text = str(value or "").strip()
    return text[:limit] or None


def result_row(result: dict, duration: float) -> dict | None:
    asin = clean_asin(result.get("asin"))
    if not ASIN.match(asin):
        return None
    minutes = result.get("duration")
    # Audible gives whole minutes.
    length = float(minutes) * 60 if isinstance(minutes, (int, float)) and minutes > 0 else 0.0
    return {
        "asin": asin,
        "title": _text(result.get("title")) or "Untitled",
        "subtitle": _text(result.get("subtitle")),
        "author": _text(result.get("author")),
        "narrator": _text(result.get("narrator")),
        "year": _text(result.get("publishedYear"), 10),
        "length": length,
        "percent_off": _percent_off(duration, length) if length and duration > 0 else None,
        "abridged": bool(result.get("abridged")),
        "cover": _cover_link(result.get("cover")),
    }


def matches(
    abs_: AbsClient, item_id: str, region: str = "us", title: str | None = None, author: str | None = None
) -> dict:
    """The book on Audible: up to ten matches for its title and author (or
    the ones the admin typed), each with its length next to the file's. The
    closest in length is suggested. Nothing is saved."""
    if region not in REGIONS:
        raise ChapterProblem(tr("Audible doesn't have that region."), 422)
    book = book_now(abs_, item_id)
    title = (title or "").strip() or book["title"]
    author = (author if author is not None else book["author"] or "").strip()
    try:
        found = abs_.get(
            "/api/search/books", provider=_provider(region), title=title, author=author, id=item_id
        )
    except AbsAuthError:
        raise
    except AbsError as e:
        if e.status is not None and e.status >= 500:
            raise ChapterProblem(
                tr("Audible's search didn't answer. Try again in a moment, or type the ASIN."), 502
            ) from None
        raise
    rows: list[dict] = []
    for result in found if isinstance(found, list) else []:
        row = result_row(result, book["duration"]) if isinstance(result, dict) else None
        if row and all(r["asin"] != row["asin"] for r in rows):
            rows.append(row)
        if len(rows) >= MAX_MATCHES:
            break
    timed = [r for r in rows if r["percent_off"] is not None]
    suggested = min(timed, key=lambda r: abs(r["percent_off"]))["asin"] if timed else None
    if suggested is None and rows:
        suggested = rows[0]["asin"]
    return {
        "book": book,
        "search": {"title": title, "author": author, "region": region},
        "matches": rows,
        "suggested": suggested,
        "warn_percent": WARN_PERCENT,
    }


def audible_cover(name: str, transport: httpx.BaseTransport | None = None) -> tuple[bytes, str]:
    """One of Audible's cover pictures, for the matches list. Only Amazon's
    picture address is fetched, redirects aren't followed, and only a
    picture under 3 MB is passed on."""
    if not re.fullmatch(COVER_NAME, name):
        raise ChapterProblem(tr("There's no such picture."), 404)
    try:
        with (
            httpx.Client(
                transport=transport,
                timeout=httpx.Timeout(10.0),
                follow_redirects=False,
                headers={"User-Agent": "Bookend"},
            ) as http,
            http.stream("GET", COVER_HOST + name) as r,
        ):
            kind = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if r.status_code != 200 or kind not in COVER_TYPES:
                raise ChapterProblem(tr("Audible doesn't have that picture."), 404)
            body = bytearray()
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_COVER_BYTES:
                    raise ChapterProblem(tr("That picture is too big."), 502)
    except httpx.HTTPError:
        raise ChapterProblem(tr("Audible's picture didn't load."), 502) from None
    return bytes(body), kind


# --- saving ------------------------------------------------------------------------


def write(abs_: AbsClient, item_id: str, chapters: list[dict]) -> dict:
    """Give the book these chapters in ABS (an empty list takes them all
    away), turning ABS's refusals into plain words."""
    body = {
        "chapters": [
            {"id": n, "start": c["start"], "end": c["end"], "title": c["title"]}
            for n, c in enumerate(chapters)
        ]
    }
    try:
        return abs_.post(f"/api/items/{item_id}/chapters", body) or {}
    except AbsError as e:
        if e.status == 403:
            raise ChapterProblem(
                tr(
                    "Your Audiobookshelf account isn't allowed to change books. In Audiobookshelf, "
                    "turn on “Can Update” for it (Settings, then Users)."
                ),
                403,
            ) from None
        if e.status in (400, 500):
            raise ChapterProblem(
                tr("Audiobookshelf wouldn't take chapters for this book. It may be missing its audio files."),
                502,
            ) from None
        raise


def save(
    abs_: AbsClient,
    item_id: str,
    *,
    asin: str,
    region: str,
    no_intro: bool,
    expect: int,
    by: str,
    keep_asin: bool = False,
) -> dict:
    """Write Audible's chapters, fitted as the admin chose, to the book in
    ABS. The list is fetched and fitted again here, so what is saved is what
    Bookend worked out, not whatever a browser sends. With ``keep_asin``,
    the ASIN is saved on the book too, so the next look needs no search."""
    shown = preview(abs_, item_id, asin, region)
    audible = shown["audible"]
    if audible is None:
        raise ChapterProblem(
            shown["problem"] or tr("Type the book's ASIN first."), shown["problem_status"] or 422
        )
    way = audible["ways"].get("no_intro" if no_intro else "as_is")
    if way is None:
        raise ChapterProblem(tr("Audible's list for this book has no intro to leave out."), 422)
    chapters = way["chapters"]
    if len(chapters) != expect:
        raise ChapterProblem(tr("Audible's list has changed since you looked. Look again, then save."), 409)
    answer = write(abs_, item_id, chapters)
    log.info(
        "Chapters saved for %s by %s: %d from Audible (%s, %s%s)",
        item_id,
        by,
        len(chapters),
        shown["asin"],
        region,
        ", intro left out" if no_intro else "",
    )
    # The chapters are in; the ASIN is extra, so trouble saving it is told,
    # not raised.
    asin_saved = None
    if keep_asin and shown["asin"] != shown["book"]["asin"]:
        try:
            abs_.patch(f"/api/items/{item_id}/media", {"metadata": {"asin": shown["asin"]}})
            asin_saved = True
            log.info("ASIN %s saved on %s by %s", shown["asin"], item_id, by)
        except AbsAuthError:
            raise
        except AbsError as e:
            log.warning("ASIN not saved on %s: %s", item_id, e)
            asin_saved = False
    return {
        "saved": len(chapters),
        "changed": bool(answer.get("updated", True)),
        "chapters": chapters,
        "asin_saved": asin_saved,
    }
