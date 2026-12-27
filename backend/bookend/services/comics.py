"""Comics from Kavita, shaped for Bookend's pages, with each person's place
kept in Bookend's own database."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import ComicProgress
from . import comic_orders, everything, versions
from .kavita import COMIC_TYPES, LOOSE, MANGA, SPECIAL_VOLUME, KavitaClient, KavitaError

# A reading order's issues, read from Kavita one series at a time, kept a while.
_order_chapters = versions.TimedCache(600.0, size=16)


class NotAComic(KavitaError):
    def __init__(self):
        super().__init__("Not found in Kavita's comics.", 404)


def library_out(lib: dict) -> dict:
    return {"id": lib["id"], "name": lib.get("name") or "Comics", "manga": lib.get("type") == MANGA}


def comic_libraries(kavita: KavitaClient) -> list[dict]:
    return [library_out(lib) for lib in kavita.libraries() if lib.get("type") in COMIC_TYPES]


def _library_types(kavita: KavitaClient) -> dict[int, int]:
    return {lib["id"]: lib.get("type") for lib in kavita.libraries()}


def series_out(s: dict) -> dict:
    sid = s.get("id", s.get("seriesId"))
    return {
        "id": sid,
        "name": s.get("localizedName") or s.get("name") or "Untitled",
        "library_id": s.get("libraryId"),
        "pages": s.get("pages"),
        "cover": f"/api/comics/series/{sid}/cover",
    }


def _card_out(c: dict) -> dict:
    out = {
        "id": int(c["id"]) if str(c["id"]).isdigit() else c["id"],
        "name": c.get("title") or "Untitled",
        "library_id": int(c["library_id"]) if str(c.get("library_id", "")).isdigit() else c.get("library_id"),
        "pages": c.get("pages"),
        "cover": c.get("cover"),
    }
    if c.get("order"):
        out.update({"issues": c["issues"], "order": True})
    return out


def _last_read(db: Session, account_id: int) -> dict[str, int]:
    rows = db.execute(
        select(ComicProgress.series_id, func.max(ComicProgress.updated_at))
        .where(ComicProgress.account_id == account_id)
        .group_by(ComicProgress.series_id)
    )
    return {str(sid): when or 0 for sid, when in rows}


def series_page(
    kavita: KavitaClient, db: Session, account_id: int, library_id: int, *, sort: str, page: int, size: int
) -> dict:
    """A Comics library's series, a page at a time; a reading order (a folder of
    numbered comics) is one series."""
    if _library_types(kavita).get(library_id) not in COMIC_TYPES:
        raise NotAComic()
    cards = [c for c in everything.comic_cards(kavita) if str(c.get("library_id")) == str(library_id)]
    by_name = sorted(cards, key=lambda c: (c.get("title") or "").casefold())
    if sort == "added":
        cards = sorted(by_name, key=lambda c: c.get("added_at") or 0, reverse=True)
    elif sort == "read":
        last = _last_read(db, account_id)

        def when(c: dict) -> int:
            ids = c.get("series_ids") or [c["id"]]
            return max((last.get(str(i), 0) for i in ids), default=0)

        cards = sorted(by_name, key=when, reverse=True)
    else:
        cards = by_name
    pages = max(1, -(-len(cards) // size))
    return {
        "items": [_card_out(c) for c in cards[(page - 1) * size : page * size]],
        "page": page,
        "pages": pages,
        "total": len(cards),
    }


def search(kavita: KavitaClient, query: str) -> list[dict]:
    """Kavita's search, comics only; an issue that's part of a reading order
    shows as the order."""
    types = _library_types(kavita)
    found = [s for s in kavita.search(query) if types.get(s.get("libraryId")) in COMIC_TYPES]
    if not found:
        return []
    orders = comic_orders.find(everything.comic_series(kavita))
    members = comic_orders.member_of(orders)
    out, shown = [], set()
    for s in found:
        order = members.get(s.get("id", s.get("seriesId")))
        if order is None:
            out.append(series_out(s))
        elif order["key"] not in shown:
            shown.add(order["key"])
            out.append(_card_out(comic_orders.card(order)))
    return out


def _order(kavita: KavitaClient, key: str) -> dict:
    order = comic_orders.find(everything.comic_series(kavita)).get(key)
    if order is None:
        raise NotAComic()
    return order


def _order_of(kavita: KavitaClient, series_id: int) -> dict | None:
    return comic_orders.member_of(comic_orders.find(everything.comic_series(kavita))).get(series_id)


def order_chapters(kavita: KavitaClient, order: dict) -> list[dict]:
    """Every issue of a reading order, in its order: each member series'
    chapters, named by the file's own name (without its number)."""
    kept = _order_chapters.get(order["key"])
    if kept is not None:
        return [dict(c) for c in kept]
    members = order["members"]

    def read(m: dict) -> list[dict]:
        return chapters_in_order(kavita.volumes(m["series_id"]), False)

    with ThreadPoolExecutor(max_workers=6) as pool:
        found = list(pool.map(read, members))
    out = []
    for m, chs in zip(members, found, strict=True):
        for ch in chs:
            ch["title"] = m["name"] if len(chs) == 1 else f"{m['name']}: {ch['title']}"
            ch["group"] = None
            ch["series_id"] = m["series_id"]
            out.append(ch)
    _order_chapters.put(order["key"], out)
    return [dict(c) for c in out]


def order_detail(kavita: KavitaClient, db: Session, account_id: int, key: str) -> dict:
    """A reading order shaped like a series: its issues in order, each
    with the person's place, and the one to continue with."""
    order = _order(kavita, key)
    chapters = order_chapters(kavita, order)
    ids = [m["series_id"] for m in order["members"]]
    rows = db.scalars(
        select(ComicProgress).where(ComicProgress.account_id == account_id, ComicProgress.series_id.in_(ids))
    )
    places = {r.chapter_id: r for r in rows}
    for ch in chapters:
        ch["place"] = _place_out(places.get(ch["id"]))
    return {
        "id": key,
        "name": order["title"],
        "library_id": int(order["library_id"]) if str(order["library_id"]).isdigit() else order["library_id"],
        "pages": order["pages"],
        "cover": order["cover"],
        "manga": False,
        "order": True,
        "issues": len(order["members"]),
        "chapters": chapters,
        "continue_id": continue_chapter(chapters, places),
    }


def _number(n: Any) -> str:
    try:
        f = float(n)
    except (TypeError, ValueError):
        return str(n or "")
    return str(int(f)) if f.is_integer() else str(f)


def chapter_title(ch: dict, volume: dict | None, manga: bool) -> str:
    if ch.get("isSpecial"):
        return ch.get("titleName") or ch.get("title") or ch.get("range") or "Special"
    if ch.get("minNumber") == LOOSE:
        if volume and volume.get("minNumber") not in (LOOSE, SPECIAL_VOLUME):
            return f"Volume {volume.get('name') or _number(volume.get('minNumber'))}"
        return ch.get("titleName") or ch.get("title") or "One-shot"
    label = ch.get("range") or _number(ch.get("minNumber"))
    name = f"Chapter {label}" if manga else f"#{label}"
    return f"{name}: {ch['titleName']}" if ch.get("titleName") else name


def _volume_key(v: dict) -> tuple:
    n = v.get("minNumber", 0)
    # Numbered volumes first, then loose chapters, then specials.
    return (n == SPECIAL_VOLUME, n == LOOSE, n)


def chapters_in_order(volumes: list[dict], manga: bool) -> list[dict]:
    out = []
    for v in sorted(volumes, key=_volume_key):
        group = None
        if v.get("minNumber") == SPECIAL_VOLUME:
            group = "Specials"
        elif v.get("minNumber") != LOOSE:
            group = f"Volume {v.get('name') or _number(v.get('minNumber'))}"
        for ch in sorted(v.get("chapters") or [], key=lambda c: c.get("sortOrder", 0)):
            out.append(
                {
                    "id": ch["id"],
                    "title": chapter_title(ch, v, manga),
                    "group": group,
                    "pages": ch.get("pages") or 0,
                    "cover": f"/api/comics/chapters/{ch['id']}/cover",
                }
            )
    return out


def _places(db: Session, account_id: int, series_id: int) -> dict[int, ComicProgress]:
    rows = db.scalars(
        select(ComicProgress).where(
            ComicProgress.account_id == account_id, ComicProgress.series_id == series_id
        )
    )
    return {r.chapter_id: r for r in rows}


def _place_out(row: ComicProgress | None) -> dict | None:
    if row is None:
        return None
    return {"page": row.page, "pages": row.pages, "finished": row.finished, "updated_at": row.updated_at}


def series_detail(kavita: KavitaClient, db: Session, account_id: int, series_id: int) -> dict:
    s = kavita.series(series_id)
    types = _library_types(kavita)
    if types.get(s.get("libraryId")) not in COMIC_TYPES:
        raise NotAComic()
    manga = types.get(s.get("libraryId")) == MANGA
    chapters = chapters_in_order(kavita.volumes(series_id), manga)
    places = _places(db, account_id, series_id)
    for ch in chapters:
        ch["place"] = _place_out(places.get(ch["id"]))
    return {
        **series_out(s),
        "manga": manga,
        "chapters": chapters,
        "continue_id": continue_chapter(chapters, places),
    }


def continue_chapter(chapters: list[dict], places: dict[int, ComicProgress]) -> int | None:
    """The chapter to open next: the last one read, or the one after it when
    that one is finished. None when nothing has been read yet."""
    if not places or not chapters:
        return None
    last = max(places.values(), key=lambda r: r.updated_at)
    ids = [c["id"] for c in chapters]
    if last.chapter_id not in ids:
        return ids[0]
    i = ids.index(last.chapter_id)
    if last.finished and i + 1 < len(ids):
        return ids[i + 1]
    return last.chapter_id


def chapter(kavita: KavitaClient, db: Session, account_id: int, chapter_id: int) -> dict:
    info = kavita.chapter_info(chapter_id)
    if info.get("libraryType") not in COMIC_TYPES:
        raise NotAComic()
    manga = info.get("libraryType") == MANGA
    series_id = info.get("seriesId")
    chapters = chapters_in_order(kavita.volumes(series_id), manga)
    ids = [c["id"] for c in chapters]
    i = ids.index(chapter_id) if chapter_id in ids else -1
    me = next((c for c in chapters if c["id"] == chapter_id), None)
    row = db.get(ComicProgress, (account_id, chapter_id))
    out = {
        "id": chapter_id,
        "series_id": series_id,
        "series_name": info.get("seriesName") or "",
        "title": me["title"] if me else (info.get("chapterTitle") or info.get("title") or ""),
        "pages": info.get("pages") or 0,
        "manga": manga,
        "previous_id": ids[i - 1] if i > 0 else None,
        "next_id": ids[i + 1] if 0 <= i < len(ids) - 1 else None,
        "place": _place_out(row),
        # Where "back" goes: the series, or the reading order it's part of.
        "series_link": str(series_id),
    }
    order = _order_of(kavita, series_id) if isinstance(series_id, int) else None
    if order is not None:
        # One issue of a reading order: previous and next step across the order.
        issues = order_chapters(kavita, order)
        order_ids = [c["id"] for c in issues]
        j = order_ids.index(chapter_id) if chapter_id in order_ids else -1
        mine = issues[j] if j >= 0 else None
        out.update(
            {
                "series_name": order["title"],
                "title": mine["title"] if mine else out["title"],
                "previous_id": order_ids[j - 1] if j > 0 else None,
                "next_id": order_ids[j + 1] if 0 <= j < len(order_ids) - 1 else None,
                "series_link": order["key"],
            }
        )
    return out


def save_place(
    kavita: KavitaClient, db: Session, account_id: int, chapter_id: int, page: int, finished: bool | None
) -> dict:
    row = db.get(ComicProgress, (account_id, chapter_id))
    if row is None:
        info = chapter(kavita, db, account_id, chapter_id)
        row = ComicProgress(
            account_id=account_id,
            chapter_id=chapter_id,
            series_id=info["series_id"],
            series_name=info["series_name"][:300],
            chapter_title=info["title"][:300],
            pages=info["pages"],
        )
        db.add(row)
    last = max(row.pages - 1, 0)
    row.page = min(page, last) if row.pages else page
    row.finished = finished if finished is not None else bool(row.pages) and row.page >= last
    row.updated_at = int(time.time())
    db.commit()
    return _place_out(row)


def continue_reading(db: Session, account_id: int, limit: int = 12) -> list[dict]:
    """Comics someone is partway through: the chapter of each series they
    read last, unless they finished it."""
    rows = db.scalars(
        select(ComicProgress)
        .where(ComicProgress.account_id == account_id)
        .order_by(ComicProgress.updated_at.desc(), ComicProgress.chapter_id.desc())
    )
    out, seen = [], set()
    for r in rows:
        if r.series_id in seen:
            continue
        seen.add(r.series_id)
        if r.finished:
            continue
        out.append(
            {
                "series_id": r.series_id,
                "series_name": r.series_name,
                "chapter_id": r.chapter_id,
                "chapter_title": r.chapter_title,
                "page": r.page,
                "pages": r.pages,
                "cover": f"/api/comics/series/{r.series_id}/cover",
            }
        )
        if len(out) >= limit:
            break
    return out
