"""The book library, read from Audiobookshelf and turned into Bookend's own
shapes, so the web and phone apps never depend on ABS's JSON.

A *card* is what lists show: title, author, cover, length, progress. A
*book* is a card plus everything the book page needs. Covers and author
pictures are served by Bookend (see api/library.py), never straight from ABS.
"""

from __future__ import annotations

import base64
from typing import Any
from urllib.parse import quote

from ..words import tr
from . import limits as limits_
from .abs import AbsClient, AbsError
from .reading import readable

# What the Library page can sort by, and ABS's name for each.
SORTS = {
    "title": "media.metadata.title",
    "author": "media.metadata.authorNameLF",
    "added": "addedAt",
    "published": "media.metadata.publishedYear",
    "length": "media.duration",
}
# What the Library page can show, by progress.
SHOWS = ("all", "not-started", "in-progress", "finished")
# Home shelves Bookend shows (ABS also has series and author shelves).
BOOK_SHELVES = (
    "continue-listening",
    "continue-reading",
    "continue-series",
    "recently-added",
    "listen-again",
    "read-again",
    "discover",
)
# The book page's rows of other books: at most this many each, and this many rows.
RELATED_PER_ROW = 12
RELATED_SERIES = 2
RELATED_AUTHORS = 3


def present(item: Any) -> bool:
    """An item whose files are on disk. Audiobookshelf keeps a book whose
    folder was moved or set aside, flagged missing (or invalid), until an
    admin removes items with issues; Bookend never lists those."""
    return (
        isinstance(item, dict)
        and bool(item.get("id"))
        and not (item.get("isMissing") or item.get("isInvalid"))
    )


def cards(found: Any, progress: dict[str, dict], limits: limits_.Limits | None = None) -> list[dict]:
    """Cards for the items that are there, as ``limits`` let the person see
    them (all of them with no limits)."""
    out = []
    for i in found or []:
        if not present(i):
            continue
        c = card(i, progress)
        if limits is not None:
            c = limits.book(c, i)
        if c is not None:
            out.append(c)
    return out


def abs_filter(group: str, value: str) -> str:
    """ABS's filter format: the group, a dot, and the value in base64."""
    return f"{group}.{quote(base64.b64encode(value.encode()).decode())}"


def progress_map(abs_: AbsClient) -> dict[str, dict]:
    """The signed-in person's progress for every book, by item id."""
    data = abs_.get("/api/me/progress") or {}
    out = {}
    for p in data.get("mediaProgress") or []:
        if p.get("libraryItemId") and not p.get("episodeId"):
            out[p["libraryItemId"]] = p
    return out


def progress_out(p: dict | None) -> dict | None:
    if not p:
        return None
    return {
        "fraction": float(p.get("progress") or 0),
        "current_time": float(p.get("currentTime") or 0),
        "ebook_fraction": float(p.get("ebookProgress") or 0),
        "ebook_location": p.get("ebookLocation") or None,
        "finished": bool(p.get("isFinished")),
        "last_update": p.get("lastUpdate"),
    }


def cover_url(item: dict) -> str | None:
    media = item.get("media") or {}
    if not media.get("coverPath"):
        return None
    version = item.get("updatedAt") or ""
    return f"/api/items/{item['id']}/cover?v={version}"


def _names(people: Any) -> str | None:
    if isinstance(people, list):
        names = [p.get("name") if isinstance(p, dict) else str(p) for p in people]
        return ", ".join(n for n in names if n) or None
    return people or None


def _series_text(metadata: dict) -> str | None:
    if metadata.get("seriesName"):
        return metadata["seriesName"]
    series = metadata.get("series")
    if isinstance(series, list) and series:
        parts = []
        for s in series:
            seq = s.get("sequence")
            parts.append(f"{s.get('name')} #{seq}" if seq else s.get("name"))
        return ", ".join(p for p in parts if p) or None
    return None


def card(item: dict, progress: dict[str, dict]) -> dict:
    media = item.get("media") or {}
    metadata = media.get("metadata") or {}
    num_tracks = media.get("numTracks")
    if num_tracks is None:
        num_tracks = len(media.get("tracks") or media.get("audioFiles") or [])
    ebook_format = media.get("ebookFormat") or (media.get("ebookFile") or {}).get("ebookFormat")
    return {
        "id": item["id"],
        "library_id": item.get("libraryId"),
        "title": metadata.get("title") or "Untitled",
        "subtitle": metadata.get("subtitle"),
        "author": metadata.get("authorName") or _names(metadata.get("authors")),
        "narrator": metadata.get("narratorName") or _names(metadata.get("narrators")),
        "series": _series_text(metadata),
        "duration": float(media.get("duration") or 0),
        "has_audio": num_tracks > 0,
        "ebook_format": ebook_format,
        "cover": cover_url(item),
        "added_at": item.get("addedAt"),
        "progress": progress_out(progress.get(item["id"])),
    }


def book(item: dict, progress: dict[str, dict]) -> dict:
    media = item.get("media") or {}
    metadata = media.get("metadata") or {}
    ebook = media.get("ebookFile")
    out = card(item, progress)
    out.update(
        {
            "description": metadata.get("description"),
            "published_year": metadata.get("publishedYear"),
            "published_date": metadata.get("publishedDate"),
            "publisher": metadata.get("publisher"),
            "language": metadata.get("language"),
            "isbn": metadata.get("isbn"),
            "genres": list(metadata.get("genres") or []),
            "tags": [t for t in media.get("tags") or [] if isinstance(t, str)],
            # Everything the book's files take up, in bytes (None when not known).
            "size": item.get("size") or media.get("size") or None,
            "authors": [{"id": a.get("id"), "name": a.get("name")} for a in metadata.get("authors") or []],
            "narrators": list(metadata.get("narrators") or []),
            "series_list": [
                {"id": s.get("id"), "name": s.get("name"), "sequence": s.get("sequence")}
                for s in metadata.get("series") or []
            ],
            "chapters": [
                {
                    "title": c.get("title"),
                    "start": float(c.get("start") or 0),
                    "end": float(c.get("end") or 0),
                }
                for c in media.get("chapters") or []
            ],
            "ebook": (
                {
                    "format": ebook.get("ebookFormat"),
                    "size": (ebook.get("metadata") or {}).get("size"),
                    "readable": readable(ebook.get("ebookFormat")),
                }
                if isinstance(ebook, dict)
                else None
            ),
        }
    )
    return out


# --- what the routes ask for ---------------------------------------------------


def book_libraries(abs_: AbsClient) -> list[dict]:
    """The book libraries Audiobookshelf lets this person see (podcast
    libraries are left out)."""
    data = abs_.get("/api/libraries") or {}
    out = []
    for lib in data.get("libraries") or []:
        if lib.get("mediaType", "book") != "book":
            continue
        out.append({"id": lib["id"], "name": lib.get("name") or "Library", "icon": lib.get("icon")})
    return out


def libraries(abs_: AbsClient) -> list[dict]:
    """The book libraries this person sees: Audiobookshelf's, less any with
    nothing in it for them."""
    out = book_libraries(abs_)
    limits = limits_.of(abs_)
    if limits is not None and limits.books_limited:
        # Leave out a library with nothing they may see (an ebook library,
        # for someone who doesn't see ebooks).
        from .everything import book_items  # here: everything imports this module

        shown = {
            lib["id"]
            for item, lib in book_items(abs_, limits.account_id)
            if limits.book(card(item, {}), item) is not None
        }
        out = [lib for lib in out if lib["id"] in shown]
    return out


def shelves(abs_: AbsClient, library_id: str, *, per_shelf: int = 12) -> list[dict]:
    raw = abs_.get(f"/api/libraries/{library_id}/personalized", limit=per_shelf) or []
    progress = progress_map(abs_)
    out = []
    for shelf in raw:
        if shelf.get("id") not in BOOK_SHELVES or shelf.get("type") != "book":
            continue
        items = cards(shelf.get("entities"), progress, limits_.of(abs_))
        if items:
            out.append({"id": shelf["id"], "label": shelf.get("label") or shelf["id"], "items": items})
    return out


def items(
    abs_: AbsClient,
    library_id: str,
    *,
    page: int = 0,
    limit: int = 48,
    sort: str = "title",
    desc: bool = False,
    show: str = "all",
) -> dict:
    params: dict[str, Any] = {
        "limit": limit,
        "page": page,
        "minified": 1,
        "sort": SORTS.get(sort, SORTS["title"]),
        "desc": 1 if desc else 0,
    }
    limits = limits_.of(abs_)
    if limits is not None and limits.books_limited:
        return _items_kept(abs_, limits, library_id, page=page, limit=limit, sort=sort, desc=desc, show=show)
    if show in SHOWS and show != "all":
        params["filter"] = abs_filter("progress", show)
    missing = _missing_count(abs_, library_id) if show == "all" else 0
    data = abs_.get(f"/api/libraries/{library_id}/items", **params) or {}
    progress = progress_map(abs_)
    results = data.get("results") or []
    shown = cards(results, progress)
    total = int(data.get("total") or 0)
    if show == "all":
        total = max(len(shown), total - missing)
    else:  # ABS takes one filter at a time: leave out the ones hidden here
        total = max(len(shown), total - (len(results) - len(shown)))
    return {
        "total": total,
        "page": page,
        "limit": limit,
        "items": shown,
    }


def _items_kept(
    abs_: AbsClient,
    limits: limits_.Limits,
    library_id: str,
    *,
    page: int,
    limit: int,
    sort: str,
    desc: bool,
    show: str,
) -> dict:
    """A library's list for someone some books are hidden from: made here
    from the whole library (kept a while, see everything.book_items), so
    pages stay full and the count is right."""
    from .everything import book_card, page_of, sorter, state  # here: everything imports this module

    progress = progress_map(abs_)
    shown = []
    for item, lib in book_items_of(abs_, limits.account_id, library_id):
        c = limits.book(book_card(item, lib, progress), item)
        if c is not None and (show == "all" or state(c) == show):
            shown.append(c)
    shown.sort(key=sorter(sort), reverse=desc)
    return page_of(shown, page, limit)


def book_items_of(abs_: AbsClient, account_id: int, library_id: str) -> list[tuple[dict, dict]]:
    from .everything import book_items  # here: everything imports this module

    return [(i, lib) for i, lib in book_items(abs_, account_id) if lib["id"] == library_id]


def _missing_count(abs_: AbsClient, library_id: str) -> int:
    """How many of a library's items Audiobookshelf flags missing or invalid
    (its "issues" filter), so the Library page's count leaves them out."""
    try:
        data = abs_.get(f"/api/libraries/{library_id}/items", limit=1, page=0, minified=1, filter="issues")
    except AbsError:
        return 0
    return int((data or {}).get("total") or 0)


def search(abs_: AbsClient, library_id: str, q: str, *, limit: int = 12) -> dict:
    data = abs_.get(f"/api/libraries/{library_id}/search", q=q, limit=limit) or {}
    progress = progress_map(abs_)
    limits = limits_.of(abs_)
    found = {
        "books": cards([m.get("libraryItem") for m in data.get("book") or []], progress, limits),
        "series": [
            {"id": m["series"]["id"], "name": m["series"].get("name")}
            for m in data.get("series") or []
            if (m.get("series") or {}).get("id")
        ],
        "authors": [{"id": a["id"], "name": a.get("name")} for a in data.get("authors") or [] if a.get("id")],
    }
    if limits is not None and limits.books_limited:
        # Only series and authors with a book they may see.
        series_names, author_names = _shown_names(abs_, limits, library_id)
        found["series"] = [s for s in found["series"] if (s["name"] or "").casefold() in series_names]
        found["authors"] = [a for a in found["authors"] if (a["name"] or "").casefold() in author_names]
    return found


def _shown_names(abs_: AbsClient, limits: limits_.Limits, library_id: str) -> tuple[set[str], set[str]]:
    """The series and author names of the library's books they may see."""
    series_names: set[str] = set()
    author_names: set[str] = set()
    for item, _ in book_items_of(abs_, limits.account_id, library_id):
        if limits.book(card(item, {}), item) is None:
            continue
        metadata = (item.get("media") or {}).get("metadata") or {}
        for part in str(metadata.get("seriesName") or "").split(","):
            name = part.strip().rsplit(" #", 1)[0].strip()
            if name:
                series_names.add(name.casefold())
        for s in metadata.get("series") or []:
            if isinstance(s, dict) and s.get("name"):
                series_names.add(str(s["name"]).casefold())
        for part in str(metadata.get("authorName") or "").split(","):
            if part.strip():
                author_names.add(part.strip().casefold())
        for a in metadata.get("authors") or []:
            if isinstance(a, dict) and a.get("name"):
                author_names.add(str(a["name"]).casefold())
    return series_names, author_names


def item(abs_: AbsClient, item_id: str) -> dict:
    data = abs_.get(f"/api/items/{item_id}", expanded=1) or {}
    if limits_.is_podcast(data):  # a podcast has its own page (services/podcasts.py)
        raise AbsError(tr("Not found."), 404)
    out = book(data, progress_map(abs_))
    limits = limits_.of(abs_)
    if limits is not None:
        seen = limits.book(out, data)
        if seen is None:
            if limits.rating_hides_book(out, data):
                raise limits_.above_rating()
            raise AbsError(tr("Not found."), 404)
        out = seen
    return out


def _author_label(name: str) -> str:
    """'Marrs, Jim; Dolan, Richard M.' (several people in one name, family
    names first, as some ebook files have them) as 'Jim Marrs and Richard M. Dolan'."""
    from .descriptions import people  # here, not at the top: descriptions -> matching -> this module

    names = people({"authors": [{"name": name}]})
    if len(names) < 2:
        return names[0] if names else name
    return tr("{first} and {last}", first=", ".join(names[:-1]), last=names[-1])


def related(abs_: AbsClient, item_id: str) -> list[dict]:
    """Rows of other books for a book's page: the rest of each of its series
    (in order), then more by each of its authors. A book shows once, in the
    first row it fits; rows with nothing left out are left out. A row that
    can't be read (the series or author is gone) is skipped, not an error."""
    data = abs_.get(f"/api/items/{item_id}") or {}
    metadata = (data.get("media") or {}).get("metadata") or {}
    library_id = data.get("libraryId")
    progress = progress_map(abs_)
    limits = limits_.of(abs_)
    seen = {item_id}
    rows: list[dict] = []

    def add(kind: str, row_id: str, label: str, found: list[dict]) -> None:
        cards = []
        for i in found:
            if not present(i) or i["id"] in seen:
                continue
            seen.add(i["id"])
            c = card(i, progress) if limits is None else limits.book(card(i, progress), i)
            if c is None:
                continue
            cards.append(c)
            if len(cards) >= RELATED_PER_ROW:
                break
        if cards:
            rows.append({"kind": kind, "id": row_id, "label": label, "items": cards})

    for s in [s for s in metadata.get("series") or [] if isinstance(s, dict) and s.get("id")][
        :RELATED_SERIES
    ]:
        if not library_id:
            break
        try:
            found = abs_.get(
                f"/api/libraries/{library_id}/items",
                minified=1,
                limit=50,
                sort="sequence",
                filter=abs_filter("series", s["id"]),
            )
        except AbsError:
            continue
        title = tr("More in {name}", name=s["name"]) if s.get("name") else tr("More in this series")
        add("series", s["id"], title, (found or {}).get("results") or [])
    for a in [a for a in metadata.get("authors") or [] if isinstance(a, dict) and a.get("id")][
        :RELATED_AUTHORS
    ]:
        try:
            found = abs_.get(f"/api/authors/{a['id']}", include="items")
        except AbsError:
            continue
        add(
            "author",
            a["id"],
            tr("More by {name}", name=_author_label(a["name"]))
            if a.get("name")
            else tr("More by this author"),
            (found or {}).get("libraryItems") or [],
        )
    return rows


def set_finished(abs_: AbsClient, item_id: str, finished: bool) -> dict | None:
    abs_.patch(f"/api/me/progress/{item_id}", {"isFinished": finished})
    return progress_out(progress_map(abs_).get(item_id))


def series(abs_: AbsClient, library_id: str, series_id: str) -> dict:
    info = abs_.get(f"/api/series/{series_id}") or {}
    data = (
        abs_.get(
            f"/api/libraries/{library_id}/items",
            minified=1,
            limit=200,
            sort="sequence",
            filter=abs_filter("series", series_id),
        )
        or {}
    )
    progress = progress_map(abs_)
    items = cards(data.get("results"), progress, limits_.of(abs_))
    _not_all_hidden(abs_, data.get("results"), items)
    return {
        "id": series_id,
        "name": info.get("name") or "Series",
        "description": info.get("description"),
        "items": items,
    }


def _not_all_hidden(abs_: AbsClient, found: list | None, seen: list[dict]) -> None:
    """A series or author page whose books are all hidden from them isn't
    shown either (its name, words and picture are about those books)."""
    limits = limits_.of(abs_)
    if seen or limits is None or not limits.books_limited or not cards(found, {}, None):
        return
    if limits.rated and cards(found, {}, limits.unrated()):
        raise limits_.above_rating()
    raise AbsError(tr("Not found."), 404)


def author(abs_: AbsClient, author_id: str) -> dict:
    data = abs_.get(f"/api/authors/{author_id}", include="items,series") or {}
    progress = progress_map(abs_)
    limits = limits_.of(abs_)
    series_list = [{"id": s["id"], "name": s.get("name")} for s in data.get("series") or [] if s.get("id")]
    if limits is not None and limits.books_limited:
        names = set()
        for i in data.get("libraryItems") or []:
            if present(i) and limits.book(card(i, {}), i) is not None:
                metadata = (i.get("media") or {}).get("metadata") or {}
                names |= {
                    str(x.get("name")).casefold() for x in metadata.get("series") or [] if isinstance(x, dict)
                }
                names |= {
                    p.strip().rsplit(" #", 1)[0].strip().casefold()
                    for p in str(metadata.get("seriesName") or "").split(",")
                }
        series_list = [x for x in series_list if (x["name"] or "").casefold() in names]
    items = cards(data.get("libraryItems"), progress, limits_.of(abs_))
    _not_all_hidden(abs_, data.get("libraryItems"), items)
    return {
        "id": author_id,
        "name": data.get("name") or "Author",
        "description": data.get("description"),
        "image": f"/api/authors/{author_id}/image?v={data.get('updatedAt') or ''}"
        if data.get("imagePath")
        else None,
        "items": items,
        "series": series_list,
    }
