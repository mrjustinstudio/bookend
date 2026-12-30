"""Comics in the move-over from BookLore or Grimmory (MOVING-OVER.md): a
BookLore comic found among Kavita's series, so its place, finished mark and
shelves land in Bookend's own comic progress and collections.

Only Kavita series the person may see are looked at (their kinds and age
rating), and only the series whose name a BookLore comic has: Kavita is
asked for those series' issues, not the whole library. A comic issue is a
"book" here with the id ``kavita-<chapter id>``, so the preview, picking
and the rest of the move-over treat it like any other."""

from __future__ import annotations

import difflib
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..api.bounds import BIGGEST
from ..models import ComicProgress
from . import comics, everything, versions
from .kavita import LOOSE, MANGA, SPECIAL_VOLUME, KavitaClient, KavitaError

log = logging.getLogger(__name__)

PREFIX = "kavita-"
# Kavita series whose issues are read for one look (one call each).
MAX_SERIES_LOOKS = 300
MAX_CHOICES = 5
# How alike two series names must be to be offered (never taken without asking).
NEAR = 0.88


def is_comic(item_id: str) -> bool:
    return item_id.startswith(PREFIX)


def chapter_id_of(item_id: str) -> int:
    return int(item_id[len(PREFIX) :])


def number_key(value: Any) -> str:
    """An issue number to compare: "#001", "1" and 1.0 are the same."""
    text = str(value if value is not None else "").strip().lstrip("#").strip()
    if not text:
        return ""
    try:
        f = float(text)
    except ValueError:
        return text.casefold()
    return str(int(f)) if f.is_integer() else str(f)


def _chapter_number(ch: dict, volume: dict) -> str:
    """The number Kavita gives an issue: its own, or its volume's for a
    volume with no numbered chapters."""
    if ch.get("isSpecial"):
        return ""
    n = ch.get("minNumber")
    if n == LOOSE:
        n = volume.get("minNumber")
        if n in (LOOSE, SPECIAL_VOLUME):
            return ""
    return number_key(n)


@dataclass
class ComicIndex:
    """The Kavita issues a look found, as move-over books, and how to find them."""

    # Move-over id -> {"series_id", "series_name", "chapter_id", "title", "pages", "library"}.
    issues: dict[str, dict] = field(default_factory=dict)
    by_path: dict[str, list[str]] = field(default_factory=dict)
    by_issue: dict[tuple[str, str], list[str]] = field(default_factory=dict)
    # Series key -> its issues, for a comic with no number (a one-shot).
    by_series: dict[str, list[str]] = field(default_factory=dict)
    exact: dict[str, set[str]] = field(default_factory=dict)  # BookLore name key -> series keys
    near: dict[str, set[str]] = field(default_factory=dict)
    # Kavita didn't answer: comics weren't looked for in it.
    unreachable: bool = False

    def find(self, e: dict) -> tuple[list[str], str, bool]:
        """The Kavita issues this BookLore comic is, how they were found, and
        whether that's sure."""
        ids = list(dict.fromkeys(i for k in e["file_keys"] for i in self.by_path.get(k, [])))
        if ids:
            # The same file name in two places (two libraries, say) is asked about.
            return (ids, "path", True) if len(ids) == 1 else (ids[:MAX_CHOICES], "similar", False)
        number = number_key(e.get("number"))
        names = _name_keys(e)
        exact = {s for n in names for s in self.exact.get(n, set())}
        near = {s for n in names for s in self.near.get(n, set())} - exact
        if number:
            ids = list(dict.fromkeys(i for s in sorted(exact) for i in self.by_issue.get((s, number), [])))
            if len(ids) == 1:
                return ids, "issue", True
            if ids:
                return ids[:MAX_CHOICES], "similar", False
            ids = list(dict.fromkeys(i for s in sorted(near) for i in self.by_issue.get((s, number), [])))
            return ids[:MAX_CHOICES], "similar", False
        # No number: a one-shot (a series with one issue) by the same name.
        alone = [self.by_series[s] for s in sorted(exact) if len(self.by_series.get(s, [])) == 1]
        if len(alone) == 1:
            return alone[0], "issue", True
        ids = [i for group in alone for i in group]
        ids += [self.by_series[s][0] for s in sorted(near) if len(self.by_series.get(s, [])) == 1]
        return list(dict.fromkeys(ids))[:MAX_CHOICES], "similar", False


def _name_keys(e: dict) -> list[str]:
    keys = [versions.title_key(e.get("series") or ""), versions.title_key(e.get("title") or "")]
    return [k for k in dict.fromkeys(keys) if k]


def wanted(e: dict) -> bool:
    return "comic" in e["kinds"]


def build(kavita: KavitaClient, entries: list[dict], limits: Any) -> ComicIndex:
    """Find the Kavita series the BookLore comics are in, and read their
    issues. Only series the person may see."""
    index = ComicIndex()
    comics_wanted = [e for e in entries if wanted(e)]
    if not comics_wanted or (limits is not None and not limits.sees("comics")):
        return index
    try:
        series = everything.comic_series(kavita)
        types = comics._library_types(kavita)
    except KavitaError as problem:
        log.warning("Move-over: Kavita didn't answer (%s); comics aren't looked for in it", problem)
        index.unreachable = True
        return index
    series = [s for s in series if limits is None or limits.comic(s["id"])]
    by_key: dict[str, list[dict]] = {}
    for s in series:
        for name in {s.get("title") or "", s.get("raw_name") or ""}:
            key = versions.title_key(name)
            if key:
                by_key.setdefault(key, []).append(s)
    # Alike names start alike: only those are compared, so a big library stays quick.
    by_start: dict[str, list[str]] = {}
    for key in by_key:
        by_start.setdefault(key[:1], []).append(key)
    to_read: dict[str, dict] = {}
    for e in comics_wanted:
        for name in _name_keys(e):
            if name in by_key:
                index.exact.setdefault(name, set()).add(name)
                for s in by_key[name]:
                    to_read.setdefault(s["id"], s)
                continue
            if name in index.near:
                continue
            index.near[name] = set()
            matcher = difflib.SequenceMatcher(None, "", name)
            for other in by_start.get(name[:1], []):
                matcher.set_seq1(other)
                if (
                    matcher.real_quick_ratio() >= NEAR
                    and matcher.quick_ratio() >= NEAR
                    and matcher.ratio() >= NEAR
                ):
                    index.near[name].add(other)
                    for s in by_key[other]:
                        to_read.setdefault(s["id"], s)
    for n, s in enumerate(to_read.values()):
        if n >= MAX_SERIES_LOOKS:
            break
        try:
            volumes = kavita.volumes(int(s["id"]))
        except (KavitaError, TypeError, ValueError):
            continue
        _add_series(index, s, volumes, types.get(_int(s.get("library_id"))) == MANGA)
    return index


def _int(value: Any) -> int | None:
    """A whole number BookLore sent, or None (also when SQLite can't hold it)."""
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if -BIGGEST <= number <= BIGGEST else None


def file_keys(path: Any) -> set[str]:
    """How a Kavita issue's file is compared with BookLore's (booklore._file_keys
    makes the same keys): its folder and name, with and without the ending.
    Never the folder alone: a series folder holds many issues."""
    parts = [p for p in str(path or "").replace("\\", "/").casefold().split("/") if p]
    if len(parts) < 2:
        return set()
    stem = parts[-1].rsplit(".", 1)[0] if "." in parts[-1] else parts[-1]
    return {"/".join(parts[-2:]), "/".join([*parts[-3:-1], stem])}


def _add_series(index: ComicIndex, s: dict, volumes: list[dict], manga: bool) -> None:
    skeys = {versions.title_key(s.get("title") or ""), versions.title_key(s.get("raw_name") or "")} - {""}
    titles = {c["id"]: c["title"] for c in comics.chapters_in_order(volumes, manga)}
    for v in volumes:
        for ch in v.get("chapters") or []:
            if not isinstance(ch, dict) or ch.get("id") is None:
                continue
            item_id = f"{PREFIX}{int(ch['id'])}"
            index.issues[item_id] = {
                "series_id": int(s["id"]),
                "series_name": s.get("title") or "",
                "chapter_id": int(ch["id"]),
                "title": titles.get(ch["id"]) or comics.chapter_title(ch, v, manga),
                "pages": int(ch.get("pages") or 0),
                "library": s.get("library") or "",
            }
            for f in ch.get("files") or []:
                if isinstance(f, dict):
                    for key in file_keys(f.get("filePath")):
                        index.by_path.setdefault(key, []).append(item_id)
            number = _chapter_number(ch, v)
            for skey in skeys:
                index.by_series.setdefault(skey, []).append(item_id)
                if number:
                    index.by_issue.setdefault((skey, number), []).append(item_id)


# --- what Bookend has, and saving -------------------------------------------------------


def progress(db: Session, account_id: int, item_ids: list[str]) -> dict[str, dict]:
    """The person's comic places, shaped like Audiobookshelf's progress
    (how far in, the page counted from 1, finished, when in ms), so the
    move-over compares them the same way."""
    chapters = [chapter_id_of(i) for i in item_ids if is_comic(i)]
    out: dict[str, dict] = {}
    if not chapters:
        return out
    rows = db.scalars(
        select(ComicProgress).where(
            ComicProgress.account_id == account_id, ComicProgress.chapter_id.in_(chapters)
        )
    )
    for row in rows:
        out[f"{PREFIX}{row.chapter_id}"] = {
            "ebookProgress": round((row.page + 1) / row.pages, 4) if row.pages else 0.0,
            "ebookLocation": str(row.page + 1),
            "isFinished": bool(row.finished),
            "lastUpdate": int(row.updated_at or 0) * 1000,
            "progress": 0.0,
        }
    return out


def apply(db: Session, account_id: int, change: dict, issue: dict, undo: dict, now_s: int) -> None:
    """Save one comic place or finished mark in Bookend (BookLore counts
    pages from 1, Kavita from 0), noting what it was for Undo."""
    chapter_id = issue["chapter_id"]
    row = db.get(ComicProgress, (account_id, chapter_id))
    old = (
        None
        if row is None
        else {"page": row.page, "pages": row.pages, "finished": row.finished, "updated_at": row.updated_at}
    )
    if row is None:
        row = ComicProgress(
            account_id=account_id,
            chapter_id=chapter_id,
            series_id=issue["series_id"],
            series_name=issue["series_name"][:300],
            chapter_title=issue["title"][:300],
            pages=issue["pages"],
        )
        db.add(row)
    pages = row.pages or issue["pages"]
    last = max(pages - 1, 0)
    if change["what"] == "finished":
        row.page, row.finished = last, True
    else:
        page = max(0, int(change["location"]) - 1)
        row.page = min(page, last) if pages else page
        row.finished = False
    row.updated_at = now_s
    db.flush()
    undo.setdefault("comics", []).append([chapter_id, old, now_s])


def put_back(db: Session, account_id: int, steps: list) -> int:
    """Undo the comic places a move-over saved. A comic read since keeps its
    newer place. Returns how many were kept."""
    kept = 0
    for chapter_id, old, written_at in steps:
        row = db.get(ComicProgress, (account_id, int(chapter_id)))
        if row is None:
            continue
        if int(row.updated_at or 0) > int(written_at) + 60:
            kept += 1
            continue
        if old is None:
            db.delete(row)
        else:
            row.page, row.pages = int(old["page"]), int(old["pages"])
            row.finished, row.updated_at = bool(old["finished"]), int(old["updated_at"])
    return kept


def now_s() -> int:
    return int(time.time())
