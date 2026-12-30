"""The Library's "All" tab: every book the person can see, from every
Audiobookshelf library (and Kavita's comics and magazines, for people who see
comics), one card per book with an icon for each kind the library has.

Reading every library takes a moment, so the lists are kept for a couple of
minutes per person (Audiobookshelf libraries) or for everyone (Kavita, whose
key can't tell people apart). Progress is always read fresh.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ComicProgress, VersionChoice
from . import comic_orders, library, versions
from . import limits as limits_
from .abs import AbsClient
from .kavita import COMIC_TYPES, KavitaClient

KEEP_SECONDS = 120.0
KAVITA_PAGE = 200
KAVITA_PAGES = 25  # at most 5,000 comic series
_books = versions.TimedCache(KEEP_SECONDS)
_comics = versions.TimedCache(KEEP_SECONDS, size=1)


def forget(account_id: int | None = None) -> None:
    """Drop what's kept (one person's, or everyone's), so the next look reads afresh."""
    _books.drop(account_id)
    if account_id is None:
        _comics.drop()


def is_magazines(name: str | None) -> bool:
    """A library of magazines: one with "Magazine" in its name."""
    return "magazine" in (name or "").lower()


def book_items(abs_: AbsClient, account_id: int) -> list[tuple[dict, dict]]:
    """Every item the person can see, with the library it's in (kept a while)."""
    kept = _books.get(account_id)
    if kept is not None:
        return kept
    out = []
    for lib in library.book_libraries(abs_):
        data = abs_.get(f"/api/libraries/{lib['id']}/items", limit=0, minified=1, sort=library.SORTS["title"])
        out += [(i, lib) for i in (data or {}).get("results") or [] if library.present(i)]
    _books.put(account_id, out)
    return out


def _epoch_ms(text: Any) -> int:
    try:
        return int(datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return 0


def comic_series(kavita: KavitaClient) -> list[dict]:
    """Every series in Kavita's comic libraries, as All-tab cards (kept a while)."""
    kept = _comics.get("all")
    if kept is not None:
        return kept
    out = []
    for lib in kavita.libraries():
        if lib.get("type") not in COMIC_TYPES:
            continue
        kind = "magazine" if is_magazines(lib.get("name")) else "comic"
        for page in range(1, KAVITA_PAGES + 1):
            items, paging = kavita.series_page(lib["id"], sort="name", page=page, size=KAVITA_PAGE)
            for s in items:
                sid = s.get("id", s.get("seriesId"))
                if sid is None:
                    continue
                out.append(
                    {
                        "id": str(sid),
                        "kind": kind,
                        "source": "kavita",
                        "library_id": str(lib["id"]),
                        "library": lib.get("name") or "Comics",
                        "title": s.get("localizedName") or s.get("name") or "Untitled",
                        # Kept to find reading orders (see comic_orders); never sent out.
                        "raw_name": s.get("name") or "",
                        "folder": s.get("lowestFolderPath") or s.get("folderPath") or "",
                        "pages": s.get("pages") or 0,
                        "author": None,
                        "cover": f"/api/comics/series/{sid}/cover",
                        "added_at": _epoch_ms(s.get("created")),
                        # When its newest issue came (magazines go by this).
                        "issue_at": _epoch_ms(s.get("lastChapterAddedUtc") or s.get("lastChapterAdded"))
                        or _epoch_ms(s.get("created")),
                        "duration": 0.0,
                        "has_audio": False,
                        "ebook_format": None,
                        "progress": None,
                    }
                )
            if not items or page >= int(paging.get("totalPages") or 1):
                break
    _comics.put("all", out)
    return out


def comic_cards(kavita: KavitaClient) -> list[dict]:
    """Kavita's series as cards, each reading order (a folder of numbered
    comics) as one card."""
    return comic_orders.collapse(comic_series(kavita))


def book_card(item: dict, lib: dict, progress: dict[str, dict]) -> dict:
    """A Library card with what the All tab and the versions list need."""
    metadata = (item.get("media") or {}).get("metadata") or {}
    out = library.card(item, progress)
    out.update(
        {
            "kind": "magazine" if is_magazines(lib.get("name")) else "book",
            "library": lib.get("name"),
            "isbn": metadata.get("isbn"),
            "language": metadata.get("language"),
            "year": metadata.get("publishedYear"),
            "size": item.get("size") or (item.get("media") or {}).get("size") or None,
        }
    )
    return out


def choices(db: Session, account_id: int) -> dict[str, str]:
    rows = db.scalars(select(VersionChoice).where(VersionChoice.account_id == account_id))
    return {r.book_key: r.item_id for r in rows}


def comic_states(db: Session, account_id: int) -> dict[str, str]:
    """Each comic series the person has opened: in progress (Bookend keeps
    places per chapter, so a series is never counted as finished here)."""
    rows = db.scalars(select(ComicProgress.series_id).where(ComicProgress.account_id == account_id))
    return {str(sid): "in-progress" for sid in rows}


def _state(card: dict, comic_state: dict[str, str]) -> str:
    if card.get("source") == "kavita":
        if card.get("order"):
            opened = any(str(sid) in comic_state for sid in card.get("series_ids", []))
            return "in-progress" if opened else "not-started"
        return comic_state.get(card["id"], "not-started")
    p = card.get("progress")
    if not p:
        return "not-started"
    if p.get("finished"):
        return "finished"
    return "in-progress" if (p.get("fraction") or p.get("ebook_fraction")) else "not-started"


def _sorter(sort: str):
    def title(c: dict) -> str:
        return versions.title_key(c.get("title")) or (c.get("title") or "").casefold()

    if sort == "author":
        return lambda c: (versions.author_key(c.get("author")) or "~", title(c))
    if sort == "added":
        return lambda c: (c.get("added_at") or 0, title(c))
    if sort == "published":
        return lambda c: (int(c.get("year") or 0) if str(c.get("year") or "").isdigit() else 0, title(c))
    if sort == "length":
        return lambda c: (c.get("duration") or 0, title(c))
    return title


sorter = _sorter


def state(card: dict) -> str:
    """A book card's progress: not-started, in-progress or finished."""
    return _state(card, {})


def _cards(abs_: AbsClient, account_id: int, progress: dict[str, dict]) -> list[dict]:
    """A card for every book the person can see, as their limits let them."""
    made = [(book_card(i, lib, progress), i) for i, lib in book_items(abs_, account_id)]
    limits = limits_.of(abs_)
    return [c for c, _ in made] if limits is None else limits.pairs(made)


def everything(
    abs_: AbsClient,
    db: Session,
    account_id: int,
    *,
    comics: list[dict] | None = None,
    sort: str = "title",
    desc: bool = False,
    show: str = "all",
) -> list[dict]:
    """Every book the person can see, one card each, sorted and filtered."""
    progress = library.progress_map(abs_)
    cards = _cards(abs_, account_id, progress)
    comics = list(comics or [])
    grouped = versions.group(cards + comics, choices(db, account_id))
    added = {c["id"]: c.get("added_at") or 0 for c in cards + comics}
    for g in grouped:
        g["title"] = versions.clean_title(g.get("title"))
        g["author"] = versions.display_author(g.get("author"))
        # Newest copy first when sorting by date added.
        g["added_at"] = max((added.get(v["id"], 0) for v in g["versions"]), default=0)
    if show != "all":
        states = comic_states(db, account_id)
        grouped = [g for g in grouped if _state(g, states) == show]
    return sorted(grouped, key=_sorter(sort), reverse=desc)


def page_of(cards: list[dict], page: int, limit: int) -> dict:
    return {
        "total": len(cards),
        "page": page,
        "limit": limit,
        "items": cards[page * limit : (page + 1) * limit],
    }


# --- one book's versions --------------------------------------------------------


def _version_out(c: dict, chosen: str | None) -> dict:
    return {
        "id": c["id"],
        "kind": c.get("kind", "book"),
        "library": c.get("library"),
        "library_id": c.get("library_id"),
        "title": c.get("title"),
        "has_audio": bool(c.get("has_audio")),
        "duration": c.get("duration") or 0,
        "ebook_format": c.get("ebook_format"),
        "language": c.get("language"),
        "size": c.get("size"),
        "added_at": c.get("added_at"),
        "progress": c.get("progress"),
        "chosen": c["id"] == chosen,
    }


def book_versions(abs_: AbsClient, db: Session, account_id: int, item_id: str) -> dict:
    """The copies of the book `item_id` is a copy of (itself included), and
    which one the person picked. A book with one copy has one version."""
    progress = library.progress_map(abs_)
    cards = _cards(abs_, account_id, progress)
    if not any(c["id"] == item_id for c in cards):
        # Added since the list was kept: read again once.
        forget(account_id)
        cards = _cards(abs_, account_id, progress)
    picked = choices(db, account_id)
    for g in versions.group(cards):
        ids = [v["id"] for v in g["versions"]]
        if item_id in ids:
            members = [c for c in cards if c["id"] in ids]
            chosen = picked.get(g["key"])
            return {"key": g["key"], "versions": [_version_out(c, chosen) for c in members]}
    return {"key": None, "versions": []}


def choose(abs_: AbsClient, db: Session, account_id: int, item_id: str) -> dict:
    """Remember `item_id` as the copy the person reads or listens to."""
    found = book_versions(abs_, db, account_id, item_id)
    if not found["key"]:
        raise LookupError(item_id)
    row = db.get(VersionChoice, (account_id, found["key"]))
    if row is None:
        row = VersionChoice(account_id=account_id, book_key=found["key"])
        db.add(row)
    row.item_id = item_id
    row.updated_at = int(time.time())
    db.commit()
    for v in found["versions"]:
        v["chosen"] = v["id"] == item_id
    return found
