"""Reading orders: a folder of numbered comics ("000- Official
Checklist.cbr", "001- The Night Watch Council.cbr", ...) that Kavita
splits into one series per file, because each file's name reads as a series
of its own. Bookend shows such a folder as one card, its issues in number
order, and the reader steps from one issue to the next across it.

Nothing in Kavita or on disk changes.
"""

from __future__ import annotations

import hashlib
import re

NUMBERED = re.compile(r"^\s*(\d{1,4})\s*[-–—.:)_]\s*(\S.*)$")
MIN_ISSUES = 3
# Most of the folder's series must be numbered, so a series folder with a
# stray "1 - Preview" isn't taken for a reading order.
SHARE = 0.6
KEY = re.compile(r"^order-[0-9a-f]{12}$")


def numbered(name: str | None) -> tuple[int, str] | None:
    m = NUMBERED.match(name or "")
    return (int(m.group(1)), m.group(2).strip()) if m else None


def folder_name(folder: str) -> str:
    return re.split(r"[\\/]", folder.rstrip("\\/"))[-1] or folder


def order_key(library_id: str, folder: str) -> str:
    return "order-" + hashlib.sha256(f"{library_id}|{folder}".encode()).hexdigest()[:12]


def find(cards: list[dict]) -> dict[str, dict]:
    """The reading orders among Kavita's series cards (each card carries the
    series' folder and raw name), keyed by their order id."""
    folders: dict[tuple[str, str], list[dict]] = {}
    for c in cards:
        folder = (c.get("folder") or "").rstrip("\\/")
        if folder:
            folders.setdefault((str(c.get("library_id")), folder), []).append(c)
    orders = {}
    for (library_id, folder), group in folders.items():
        issues = [
            (n, rest, c)
            for c in group
            if (hit := numbered(c.get("raw_name") or c.get("title")))
            for n, rest in [hit]
        ]
        if len(issues) < MIN_ISSUES or len(issues) < SHARE * len(group):
            continue
        issues.sort(key=lambda x: (x[0], x[1].casefold()))
        first = issues[0][2]
        key = order_key(library_id, folder)
        orders[key] = {
            "key": key,
            "title": folder_name(folder),
            "library_id": library_id,
            "library": first.get("library"),
            "kind": first.get("kind", "comic"),
            "cover": first.get("cover"),
            "added_at": max((c.get("added_at") or 0 for _, _, c in issues), default=0),
            "pages": sum(c.get("pages") or 0 for _, _, c in issues),
            "members": [{"series_id": int(c["id"]), "number": n, "name": rest} for n, rest, c in issues],
        }
    return orders


def member_of(orders: dict[str, dict]) -> dict[int, dict]:
    """Series id -> the reading order it's part of."""
    return {m["series_id"]: o for o in orders.values() for m in o["members"]}


def card(order: dict) -> dict:
    """The order as one All-tab / Comics card."""
    return {
        "id": order["key"],
        "kind": order["kind"],
        "source": "kavita",
        "library_id": order["library_id"],
        "library": order["library"],
        "title": order["title"],
        "author": None,
        "cover": order["cover"],
        "added_at": order["added_at"],
        "duration": 0.0,
        "has_audio": False,
        "ebook_format": None,
        "progress": None,
        "pages": order["pages"],
        "issues": len(order["members"]),
        "series_ids": [m["series_id"] for m in order["members"]],
        "order": True,
    }


def collapse(cards: list[dict]) -> list[dict]:
    """Kavita's series cards with each reading order's issues replaced by
    one card for the order, and the folder (a server path) left out."""
    orders = find(cards)
    members = member_of(orders)
    out, shown = [], set()
    for c in cards:
        sid = int(c["id"]) if str(c.get("id", "")).isdigit() else None
        order = members.get(sid) if sid is not None else None
        if order is not None:
            if order["key"] not in shown:
                shown.add(order["key"])
                out.append(card(order))
            continue
        out.append({k: v for k, v in c.items() if k not in ("folder", "raw_name")})
    return out
