"""Collections: shared ones (Audiobookshelf's, made by admins), personal ones
(someone's own, like a playlist, kept in Bookend) and automatic ones (rules
admins set; Bookend keeps an Audiobookshelf collection up to date with each).

Audiobookshelf keeps a collection in one library, so an audiobook and its
ebook can't share one. Bookend shows same-named collections in different
libraries as one collection, one card per book, and keeps them in step when
an admin changes it here.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CollectionRule, PersonalCollection, PersonalCollectionItem
from ..words import keep, tr
from . import library, pictures, versions
from . import limits as limits_
from .abs import AbsClient, AbsError
from .everything import book_card, book_items, choices
from .versions import TimedCache

log = logging.getLogger(__name__)

RULE_KINDS = ("series", "author", "genre", "tag", "list", "smart")
MAX_PERSONAL = 200  # collections per person
MAX_ITEMS = 2000  # books in one collection
COVERS = 4  # pictures on a collection's card
_shared = TimedCache(seconds=120, size=200)


class CollectionProblem(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def forget() -> None:
    _shared.drop()


def name_key(name: str | None) -> str:
    return re.sub(r"\s+", " ", (name or "").strip()).casefold()


def _now() -> int:
    return int(time.time())


# --- the books a person can see, as cards --------------------------------------------


class Shelf:
    """Everything one person can see, to turn item ids into cards."""

    def __init__(self, abs_: AbsClient, db: Session, account_id: int, comics: list[dict] | None = None):
        progress = library.progress_map(abs_)
        limits = limits_.of(abs_)
        self.items: dict[str, dict] = {}
        self.cards: dict[str, dict] = {}
        for item, lib in book_items(abs_, account_id):
            card = book_card(item, lib, progress)
            if limits is not None:
                card = limits.book(card, item)
                if card is None:  # a book they may not see is left out everywhere
                    continue
            self.items[item["id"]] = {**item, "_library": lib}
            self.cards[item["id"]] = card
        self.comics = {c["id"]: c for c in comics or []}
        self.chosen = choices(db, account_id)

    def card(self, source: str, item_id: str) -> dict | None:
        return self.comics.get(item_id) if source == "kavita" else self.cards.get(item_id)

    def copies(self) -> dict[str, list[str]]:
        """Each book's item id -> the ids of every copy of that book."""
        if getattr(self, "_copies", None) is None:
            self._copies = {}
            for g in versions.group(list(self.cards.values())):
                ids = [v["id"] for v in g["versions"]]
                for i in ids:
                    self._copies[i] = ids
        return self._copies

    def library_of(self, item_id: str) -> str | None:
        item = self.items.get(item_id)
        return item["libraryId"] if item else None

    def grouped(self, refs: Iterable[tuple[str, str]]) -> list[dict]:
        """Cards for (source, id) pairs in order, one per book."""
        cards = [c for c in (self.card(s, i) for s, i in refs) if c is not None]
        place = {(c.get("source") or "abs", c["id"]): n for n, c in enumerate(cards)}
        out = versions.group(cards, self.chosen)
        # In the collection's order (grouping puts comics last).
        out.sort(
            key=lambda g: min(place.get((v.get("source") or "abs", v["id"]), 1e9) for v in g["versions"])
        )
        for g in out:
            g["title"] = versions.clean_title(g.get("title"))
            g["author"] = versions.display_author(g.get("author"))
        return out


def _cover(card: dict) -> str | None:
    return card.get("cover")


def _summary(cid: str, name: str, description: str, cards: list[dict], **extra) -> dict:
    return {
        "id": cid,
        "name": name,
        "description": description or "",
        "count": len(cards),
        "covers": [c for c in (_cover(x) for x in cards) if c][:COVERS],
        **extra,
    }


# --- shared collections (Audiobookshelf) ----------------------------------------------


def abs_collections(abs_: AbsClient, account_id: int) -> list[dict]:
    """Every Audiobookshelf collection the person can see: id, library, name,
    description and the item ids in order."""
    kept = _shared.get(account_id)
    if kept is not None:
        return kept
    out = []
    for lib in library.libraries(abs_):
        data = abs_.get(f"/api/libraries/{lib['id']}/collections") or {}
        for c in data.get("results") or []:
            if not isinstance(c, dict) or not c.get("id"):
                continue
            out.append(
                {
                    "id": c["id"],
                    "library_id": c.get("libraryId") or lib["id"],
                    "name": c.get("name") or "Collection",
                    "description": c.get("description") or "",
                    "items": [b["id"] for b in c.get("books") or [] if isinstance(b, dict) and b.get("id")],
                }
            )
    _shared.put(account_id, out)
    return out


def merged(parts: list[dict]) -> list[dict]:
    """Same-named collections as one: id (the first part's), name, parts."""
    groups: dict[str, dict] = {}
    for p in parts:
        key = name_key(p["name"])
        if key not in groups:
            groups[key] = {"id": p["id"], "name": p["name"], "description": p["description"], "parts": []}
        g = groups[key]
        g["parts"].append(p)
        if not g["description"] and p["description"]:
            g["description"] = p["description"]
    return list(groups.values())


def merged_order(parts: list[dict]) -> list[str]:
    """The item ids of same-named collections in one order: each library's
    collection keeps its own order, and they are woven together by how far
    along each book is in its own collection."""
    place: dict[str, float] = {}
    first: dict[str, int] = {}
    n = 0
    for p in parts:
        size = max(len(p["items"]), 1)
        for i, item in enumerate(p["items"]):
            place.setdefault(item, i / size)
            first.setdefault(item, n)
            n += 1
    return sorted(place, key=lambda item: (place[item], first[item]))


def rule_parts(db: Session) -> dict[str, int]:
    """Audiobookshelf collection id -> the rule that keeps it."""
    out = {}
    for rule in db.scalars(select(CollectionRule)):
        for cid in json.loads(rule.abs_ids or "{}").values():
            out[cid] = rule.id
    return out


def shared_list(abs_: AbsClient, db: Session, shelf: Shelf, account_id: int) -> list[dict]:
    auto = rule_parts(db)
    out = []
    for g in merged(abs_collections(abs_, account_id)):
        cards = shelf.grouped(("abs", i) for i in merged_order(g["parts"]))
        rule = next((auto[p["id"]] for p in g["parts"] if p["id"] in auto), None)
        out.append(
            _summary(
                g["id"],
                g["name"],
                g["description"],
                cards,
                kind="shared",
                rule=rule,
                picture=pictures.artwork(db, account_id, f"shared:{g['id']}"),
            )
        )
    return sorted(out, key=lambda c: name_key(c["name"]))


def find_shared(abs_: AbsClient, account_id: int, cid: str) -> dict:
    for g in merged(abs_collections(abs_, account_id)):
        if any(p["id"] == cid for p in g["parts"]):
            return g
    raise CollectionProblem(tr("That collection isn't there any more."), 404)


def shared_detail(abs_: AbsClient, db: Session, shelf: Shelf, account_id: int, cid: str) -> dict:
    g = find_shared(abs_, account_id, cid)
    auto = rule_parts(db)
    rule = next((auto[p["id"]] for p in g["parts"] if p["id"] in auto), None)
    cards = shelf.grouped(("abs", i) for i in merged_order(g["parts"]))
    picture = pictures.artwork(db, account_id, f"shared:{g['id']}")
    return {
        **_summary(g["id"], g["name"], g["description"], cards, kind="shared", rule=rule, picture=picture),
        "items": cards,
    }


def _ids_by_library(shelf: Shelf, item_ids: Iterable[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for item_id in item_ids:
        lib = shelf.library_of(item_id)
        if lib is None:
            raise CollectionProblem(tr("One of those books isn't in a library you can see."), 404)
        if item_id not in out.setdefault(lib, []):
            out[lib].append(item_id)
    return out


def _with_copies(shelf: Shelf, item_ids: Iterable[str]) -> list[str]:
    """The items and every other copy of the same books (an audiobook's ebook)."""
    copies = shelf.copies()
    out: list[str] = []
    for i in dict.fromkeys(item_ids):
        for c in copies.get(i, [i]):
            if c in shelf.cards and c not in out:
                out.append(c)
    return out


def create_shared(
    abs_: AbsClient, shelf: Shelf, account_id: int, name: str, description: str, item_ids: list[str]
) -> str:
    if any(name_key(c["name"]) == name_key(name) for c in abs_collections(abs_, account_id)):
        raise CollectionProblem(tr("There's a collection with that name already."), 409)
    by_lib = _ids_by_library(shelf, _with_copies(shelf, item_ids))
    if not by_lib:
        raise CollectionProblem(tr("Pick at least one book for the collection."))
    first = None
    for lib, ids in by_lib.items():
        made = abs_.post(
            "/api/collections", {"libraryId": lib, "name": name, "description": description, "books": ids}
        )
        first = first or (made or {}).get("id")
    forget()
    return first


def add_shared(abs_: AbsClient, shelf: Shelf, account_id: int, cid: str, item_id: str) -> None:
    g = find_shared(abs_, account_id, cid)
    for lib, ids in _ids_by_library(shelf, _with_copies(shelf, [item_id])).items():
        part = next((p for p in g["parts"] if p["library_id"] == lib), None)
        if part is None:
            abs_.post(
                "/api/collections",
                {"libraryId": lib, "name": g["name"], "description": g["description"], "books": ids},
            )
            continue
        new = [i for i in ids if i not in part["items"]]
        if new:
            abs_.post(f"/api/collections/{part['id']}/batch/add", {"books": new})
    forget()


def remove_shared(abs_: AbsClient, shelf: Shelf, account_id: int, cid: str, item_id: str) -> None:
    g = find_shared(abs_, account_id, cid)
    gone = set(_with_copies(shelf, [item_id])) | {item_id}
    for part in g["parts"]:
        drop = [i for i in part["items"] if i in gone]
        if not drop:
            continue
        left = [i for i in part["items"] if i not in gone]
        if not left and len(g["parts"]) > 1:
            abs_.delete(f"/api/collections/{part['id']}")
        else:
            abs_.post(f"/api/collections/{part['id']}/batch/remove", {"books": drop})
    forget()


def change_shared(
    abs_: AbsClient,
    shelf: Shelf,
    account_id: int,
    cid: str,
    *,
    name: str | None = None,
    description: str | None = None,
    order: list[str] | None = None,
) -> None:
    g = find_shared(abs_, account_id, cid)
    if name is not None and name_key(name) != name_key(g["name"]):
        if any(name_key(c["name"]) == name_key(name) for c in abs_collections(abs_, account_id)):
            raise CollectionProblem(tr("There's a collection with that name already."), 409)
    full = _with_copies(shelf, order) if order is not None else None
    for part in g["parts"]:
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if description is not None:
            body["description"] = description
        if full is not None:
            ranked = [i for i in full if i in part["items"]]
            body["books"] = ranked + [i for i in part["items"] if i not in ranked]
        if body:
            abs_.patch(f"/api/collections/{part['id']}", body)
    forget()


def delete_shared(abs_: AbsClient, account_id: int, cid: str) -> None:
    for part in find_shared(abs_, account_id, cid)["parts"]:
        abs_.delete(f"/api/collections/{part['id']}")
    forget()


# --- personal collections (Bookend) ----------------------------------------------------


def _mine(db: Session, account_id: int, cid: int) -> PersonalCollection:
    row = db.get(PersonalCollection, cid)
    if row is None or row.account_id != account_id:
        raise CollectionProblem(tr("That collection isn't there any more."), 404)
    return row


def _refs(db: Session, cid: int) -> list[tuple[str, str]]:
    rows = db.scalars(
        select(PersonalCollectionItem)
        .where(PersonalCollectionItem.collection_id == cid)
        .order_by(PersonalCollectionItem.position, PersonalCollectionItem.added_at)
    )
    return [(r.source, r.item_id) for r in rows]


def personal_list(db: Session, shelf: Shelf, account_id: int) -> list[dict]:
    rows = db.scalars(
        select(PersonalCollection)
        .where(PersonalCollection.account_id == account_id)
        .order_by(func.lower(PersonalCollection.name))
    )
    return [
        _summary(
            str(r.id),
            r.name,
            r.description,
            shelf.grouped(_refs(db, r.id)),
            kind="mine",
            picture=pictures.artwork(db, account_id, f"mine:{r.id}"),
        )
        for r in rows
    ]


def personal_detail(db: Session, shelf: Shelf, account_id: int, cid: int) -> dict:
    row = _mine(db, account_id, cid)
    cards = shelf.grouped(_refs(db, row.id))
    picture = pictures.artwork(db, account_id, f"mine:{row.id}")
    return {
        **_summary(str(row.id), row.name, row.description, cards, kind="mine", picture=picture),
        "items": cards,
    }


def create_personal(db: Session, account_id: int, name: str, description: str = "") -> PersonalCollection:
    count = db.scalar(select(func.count()).where(PersonalCollection.account_id == account_id)) or 0
    if count >= MAX_PERSONAL:
        raise CollectionProblem(
            tr("You have {count} collections, the most there can be.", count=MAX_PERSONAL), 429
        )
    now = _now()
    row = PersonalCollection(
        account_id=account_id, name=name, description=description, created_at=now, updated_at=now
    )
    db.add(row)
    db.commit()
    return row


def add_personal(db: Session, shelf: Shelf, account_id: int, cid: int, source: str, item_id: str) -> None:
    row = _mine(db, account_id, cid)
    if shelf.card(source, item_id) is None:
        raise CollectionProblem(tr("That book isn't in a library you can see."), 404)
    if db.get(PersonalCollectionItem, (row.id, source, item_id)) is not None:
        return
    count = db.scalar(select(func.count()).where(PersonalCollectionItem.collection_id == row.id)) or 0
    if count >= MAX_ITEMS:
        raise CollectionProblem(tr("A collection can have {count} books at most.", count=MAX_ITEMS), 429)
    last = db.scalar(
        select(func.max(PersonalCollectionItem.position)).where(
            PersonalCollectionItem.collection_id == row.id
        )
    )
    now = _now()
    db.add(
        PersonalCollectionItem(
            collection_id=row.id, source=source, item_id=item_id, position=(last or 0) + 1, added_at=now
        )
    )
    row.updated_at = now
    db.commit()


def remove_personal(db: Session, account_id: int, cid: int, source: str, item_ids: Iterable[str]) -> None:
    row = _mine(db, account_id, cid)
    for item_id in item_ids:
        found = db.get(PersonalCollectionItem, (row.id, source, item_id))
        if found is not None:
            db.delete(found)
    row.updated_at = _now()
    db.commit()


def change_personal(
    db: Session,
    account_id: int,
    cid: int,
    *,
    name: str | None = None,
    description: str | None = None,
    order: list[tuple[str, str]] | None = None,
) -> None:
    row = _mine(db, account_id, cid)
    if name is not None:
        row.name = name
    if description is not None:
        row.description = description
    if order is not None:
        rank = {ref: n for n, ref in enumerate(dict.fromkeys(order))}
        items = db.scalars(
            select(PersonalCollectionItem).where(PersonalCollectionItem.collection_id == row.id)
        )
        for item in sorted(items, key=lambda i: (rank.get((i.source, i.item_id), len(rank)), i.position)):
            item.position = rank.get((item.source, item.item_id), len(rank) + item.position)
    row.updated_at = _now()
    db.commit()


def delete_personal(db: Session, account_id: int, cid: int) -> None:
    row = _mine(db, account_id, cid)
    db.query(PersonalCollectionItem).filter(PersonalCollectionItem.collection_id == row.id).delete()
    db.delete(row)
    db.commit()


def holding(
    db: Session, abs_: AbsClient | None, account_id: int, source: str, ids: set[str], *, shared: bool
) -> dict:
    """Which collections hold one book (any of its copies' ids): the person's
    own, and (for admins) the shared ones that aren't automatic."""
    mine = []
    rows = db.scalars(
        select(PersonalCollection)
        .where(PersonalCollection.account_id == account_id)
        .order_by(func.lower(PersonalCollection.name))
    )
    for r in rows:
        has = db.scalar(
            select(func.count()).where(
                PersonalCollectionItem.collection_id == r.id,
                PersonalCollectionItem.source == source,
                PersonalCollectionItem.item_id.in_(ids),
            )
        )
        mine.append({"id": str(r.id), "name": r.name, "has": bool(has)})
    out: dict[str, Any] = {"mine": mine}
    if shared and abs_ is not None and source == "abs":
        auto = rule_parts(db)
        out["shared"] = [
            {"id": g["id"], "name": g["name"], "has": any(i in p["items"] for p in g["parts"] for i in ids)}
            for g in sorted(merged(abs_collections(abs_, account_id)), key=lambda g: name_key(g["name"]))
            if not any(p["id"] in auto for p in g["parts"])
        ]
    return out


# --- automatic collections -------------------------------------------------------------

_SERIES_PART = re.compile(r"^(.*?)\s*#\s*([\d.]+)\s*$")


def series_of(series_name: str | None) -> list[tuple[str, float | None]]:
    """ "Rama #2, Other #1.5" (Audiobookshelf's short form) as names and numbers."""
    out = []
    for part in (series_name or "").split(", "):
        part = part.strip()
        if not part:
            continue
        m = _SERIES_PART.match(part)
        if m:
            try:
                out.append((m.group(1), float(m.group(2))))
            except ValueError:
                out.append((m.group(1), None))
        else:
            out.append((part, None))
    return out


def facts(item: dict) -> dict:
    """What rules look at, from Audiobookshelf's short form of a book."""
    media = item.get("media") or {}
    md = media.get("metadata") or {}
    year = str(md.get("publishedYear") or "")
    return {
        "id": item.get("id"),
        "library_id": item.get("libraryId"),
        "title": md.get("title") or "",
        "authors": [a.strip() for a in re.split(r",\s*|\s*&\s*", md.get("authorName") or "") if a.strip()],
        "narrators": [n.strip() for n in (md.get("narratorName") or "").split(",") if n.strip()],
        "series": series_of(md.get("seriesName")),
        "genres": [g for g in md.get("genres") or [] if isinstance(g, str)],
        "tags": [t for t in media.get("tags") or [] if isinstance(t, str)],
        "year": int(year[:4]) if year[:4].isdigit() else None,
        "publisher": md.get("publisher") or "",
        "language": md.get("language") or "",
        "isbn": md.get("isbn"),
        "added": int(item.get("addedAt") or 0) // 1000,
        "hours": float(media.get("duration") or 0) / 3600,
        "audio": bool(media.get("numAudioFiles") or media.get("numTracks") or media.get("duration")),
        "ebook": bool(media.get("ebookFormat") or media.get("ebookFile")),
    }


def _same(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def _has(values: list[str], wanted: str) -> bool:
    return any(_same(v, wanted) for v in values)


SMART_FIELDS = {
    "title": ("text",),
    "author": ("text",),
    "narrator": ("text",),
    "publisher": ("text",),
    "language": ("text",),
    "genre": ("text",),
    "tag": ("text",),
    "year": ("number",),
    "hours": ("number",),
    "added_days": ("number",),
    "format": ("format",),
}


def _condition(f: dict, c: dict, now: int) -> bool:
    field, op, value = c.get("field"), c.get("op"), c.get("value")
    if field == "format":
        return f["audio"] if value == "audiobook" else f["ebook"] if value == "ebook" else False
    if field in ("year", "hours", "added_days"):
        try:
            n = float(value)
        except (TypeError, ValueError):
            return False
        have = (
            f["year"]
            if field == "year"
            else f["hours"]
            if field == "hours"
            else (now - f["added"]) / 86400
            if f["added"]
            else None
        )
        if have is None:
            return False
        if field == "added_days":  # "added in the last N days"
            return have <= n
        return have < n if op == "under" else have > n if op == "over" else have == n
    text = str(value or "").strip().casefold()
    if not text:
        return False
    pool = {
        "title": [f["title"]],
        "author": f["authors"],
        "narrator": f["narrators"],
        "publisher": [f["publisher"]],
        "language": [f["language"]],
        "genre": f["genres"],
        "tag": f["tags"],
    }.get(field, [])
    if op == "contains":
        return any(text in v.casefold() for v in pool)
    if op == "not":
        return not any(text == v.casefold() for v in pool)
    return any(text == v.casefold() for v in pool)


def _sort_key(sort: str):
    def title(f: dict) -> str:
        return versions.title_key(f["title"]) or f["title"].casefold()

    if sort == "author":
        return lambda f: (versions.author_key(", ".join(f["authors"])) or "~", title(f))
    if sort == "published":
        return lambda f: (f["year"] or 0, title(f))
    if sort == "added":
        return lambda f: (f["added"], title(f))
    if sort == "length":
        return lambda f: (f["hours"], title(f))
    return title


def matches(kind: str, rule: dict, books: list[dict], *, wanted: list[dict] | None = None) -> list[dict]:
    """The books a rule picks, in the collection's order. `wanted` is a
    Bindarr list's books, for a list rule."""
    now = _now()
    if kind == "series":
        name = str(rule.get("value") or "")
        picked = [
            (b, next(n for s, n in b["series"] if _same(s, name)))
            for b in books
            if any(_same(s, name) for s, _ in b["series"])
        ]
        picked.sort(key=lambda bn: (bn[1] if bn[1] is not None else 1e9, _sort_key("title")(bn[0])))
        return [b for b, _ in picked]
    if kind == "author":
        name = str(rule.get("value") or "")
        return sorted((b for b in books if _has(b["authors"], name)), key=_sort_key("published"))
    if kind in ("genre", "tag"):
        values = [str(v) for v in rule.get("values") or [] if str(v).strip()]
        if not values:
            return []
        field = "genres" if kind == "genre" else "tags"
        test = all if rule.get("match") == "all" else any
        return sorted((b for b in books if test(_has(b[field], v) for v in values)), key=_sort_key("title"))
    if kind == "list":
        by_isbn: dict[str, list[dict]] = {}
        by_key: dict[str, list[dict]] = {}
        for b in books:
            if b["isbn"] and versions.isbn_key(b["isbn"]):
                by_isbn.setdefault(versions.isbn_key(b["isbn"]), []).append(b)
            key = versions.group_key({"title": b["title"], "author": ", ".join(b["authors"])})
            by_key.setdefault(key, []).append(b)
        out: list[dict] = []
        for w in wanted or []:
            found = by_isbn.get(versions.isbn_key(w.get("isbn13")) or "") or by_key.get(
                versions.group_key({"title": w.get("title"), "author": w.get("author")}), []
            )
            out += [b for b in found if b not in out]
        return out
    if kind == "smart":
        conditions = [c for c in rule.get("conditions") or [] if isinstance(c, dict)]
        if not conditions:
            return []
        test = any if rule.get("match") == "any" else all
        picked = [b for b in books if test(_condition(b, c, now) for c in conditions)]
        picked.sort(key=_sort_key(str(rule.get("sort") or "title")), reverse=bool(rule.get("desc")))
        limit = rule.get("limit")
        return picked[: int(limit)] if isinstance(limit, int) and limit > 0 else picked
    return []


# A book page's details that open a list of every book sharing them.
BROWSE_FIELDS = {
    "series": keep("Series"),
    "author": keep("By"),
    "narrator": keep("Read by"),
    "publisher": keep("Publisher"),
    "genre": keep("Genre"),
    "tag": keep("Tag"),
    "language": keep("Language"),
    "year": keep("Published in"),
}


def browse(shelf: Shelf, field: str, value: str, sort: str | None = None, desc: bool = False) -> list[dict]:
    """Every book the person can see with this detail, one card per book: a
    series in series order, an author's books by year, the rest by title."""
    books = [facts(item) for item in shelf.items.values()]
    if field in ("series", "author"):
        picked = matches(field, {"value": value}, books)
        if sort:
            picked.sort(key=_sort_key(sort), reverse=desc)
    else:
        condition = {"field": field, "op": "is", "value": value}
        picked = matches("smart", {"conditions": [condition], "sort": sort or "title", "desc": desc}, books)
    return shelf.grouped(("abs", b["id"]) for b in picked)


def check_rule(kind: str, rule: dict) -> None:
    """CollectionProblem when a rule can't work."""
    if kind not in RULE_KINDS:
        raise CollectionProblem(tr("That isn't a kind of automatic collection."))
    if kind in ("series", "author") and not str(rule.get("value") or "").strip():
        raise CollectionProblem(tr("Name the series.") if kind == "series" else tr("Name the author."))
    if kind in ("genre", "tag") and not [v for v in rule.get("values") or [] if str(v).strip()]:
        raise CollectionProblem(
            tr("Name at least one genre.") if kind == "genre" else tr("Name at least one tag.")
        )
    if kind == "list" and not isinstance(rule.get("list_id"), int):
        raise CollectionProblem(tr("Pick a Bindarr list."))
    if kind == "smart":
        conditions = rule.get("conditions") or []
        if not conditions:
            raise CollectionProblem(tr("Add at least one condition."))
        for c in conditions:
            if not isinstance(c, dict) or c.get("field") not in SMART_FIELDS:
                raise CollectionProblem(tr("One of the conditions isn't one Bookend knows."))


def every_book(abs_: AbsClient, library_ids: list[str] | None = None) -> list[dict]:
    """Every book in the book libraries (or the ones named), as rule facts."""
    out = []
    for lib in library.libraries(abs_):
        if library_ids and lib["id"] not in library_ids:
            continue
        data = abs_.get(f"/api/libraries/{lib['id']}/items", limit=0, minified=1) or {}
        out += [
            facts({**i, "libraryId": i.get("libraryId") or lib["id"]})
            for i in data.get("results") or []
            if library.present(i)
        ]
    return out


def rule_out(row: CollectionRule) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "kind": row.kind,
        "rule": json.loads(row.rule or "{}"),
        "library_ids": json.loads(row.library_ids or "[]"),
        "collections": len(json.loads(row.abs_ids or "{}")),
        "last_run": row.last_run or None,
        "last_count": row.last_count,
        "last_error": row.last_error,
    }


def _sync_library(
    abs_: AbsClient, row: CollectionRule, lib: str, ids: list[str], existing: dict | None
) -> str | None:
    """Make the rule's collection in one library hold exactly `ids`, in order.
    The collection's id, or None when there's none (no books)."""
    if not ids:
        if existing:
            try:
                abs_.delete(f"/api/collections/{existing['id']}")
            except AbsError as e:
                if e.status != 403:
                    raise
                abs_.post(f"/api/collections/{existing['id']}/batch/remove", {"books": existing["items"]})
        return None
    if existing is None:
        made = abs_.post(
            "/api/collections",
            {"libraryId": lib, "name": row.name, "description": row.description, "books": ids},
        )
        return (made or {}).get("id")
    new = [i for i in ids if i not in existing["items"]]
    if new:
        abs_.post(f"/api/collections/{existing['id']}/batch/add", {"books": new})
    old = [i for i in existing["items"] if i not in ids]
    if old:
        abs_.post(f"/api/collections/{existing['id']}/batch/remove", {"books": old})
    body: dict[str, Any] = {}
    if [i for i in existing["items"] if i in ids] + new != ids:
        body["books"] = ids
    if existing["name"] != row.name:
        body["name"] = row.name
    if (existing["description"] or "") != (row.description or ""):
        body["description"] = row.description
    if body:
        abs_.patch(f"/api/collections/{existing['id']}", body)
    return existing["id"]


def run_rule(
    abs_: AbsClient, db: Session, row: CollectionRule, books: list[dict], wanted: list[dict] | None = None
) -> int:
    """Bring one automatic collection up to date. The number of books in it."""
    libs = json.loads(row.library_ids or "[]")
    picked = matches(
        row.kind,
        json.loads(row.rule or "{}"),
        [b for b in books if not libs or b["library_id"] in libs],
        wanted=wanted,
    )
    by_lib: dict[str, list[str]] = {}
    for b in picked:
        by_lib.setdefault(b["library_id"], []).append(b["id"])
    kept = json.loads(row.abs_ids or "{}")
    now_there = {}
    for lib_meta in library.libraries(abs_):
        data = abs_.get(f"/api/libraries/{lib_meta['id']}/collections") or {}
        for c in data.get("results") or []:
            now_there[c["id"]] = {
                "id": c["id"],
                "library_id": c.get("libraryId") or lib_meta["id"],
                "name": c.get("name") or "",
                "description": c.get("description") or "",
                "items": [b["id"] for b in c.get("books") or [] if isinstance(b, dict)],
            }
    new_ids = {}
    for lib in set(by_lib) | set(kept):
        existing = now_there.get(kept.get(lib, ""))
        if existing is None:  # made by hand in Audiobookshelf with the same name: take it over
            existing = next(
                (
                    c
                    for c in now_there.values()
                    if c["library_id"] == lib and name_key(c["name"]) == name_key(row.name)
                ),
                None,
            )
        cid = _sync_library(abs_, row, lib, by_lib.get(lib, []), existing)
        if cid:
            new_ids[lib] = cid
    row.abs_ids = json.dumps(new_ids)
    count = len(
        versions.group(
            [
                {"id": b["id"], "title": b["title"], "author": ", ".join(b["authors"]), "isbn": b["isbn"]}
                for b in picked
            ]
        )
    )
    row.last_run, row.last_count, row.last_error = _now(), count, None
    db.commit()
    forget()
    return count


def drop_rule(abs_: AbsClient | None, db: Session, row: CollectionRule, *, keep: bool) -> None:
    """Delete an automatic collection's rule, and (unless `keep`) the
    Audiobookshelf collections it kept."""
    if not keep and abs_ is not None:
        for cid in json.loads(row.abs_ids or "{}").values():
            try:
                abs_.delete(f"/api/collections/{cid}")
            except AbsError as e:
                if e.status != 404:
                    raise
    db.delete(row)
    db.commit()
    forget()
