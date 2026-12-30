"""One card per book.

A book can be in the library more than once: an audiobook and an ebook (often
in two libraries), an EPUB and a PDF, or two copies filed by mistake. Copies
whose titles and authors match are one book: lists show one card with a small
icon for each kind the library has, and Read or Listen asks which copy (the
"version") when there's more than one, remembering the answer per person.

Titles are compared the way Bindarr compares them: "Ready Player Two
(9781524761356)" is "Ready Player Two", "Artemis: A Novel" is "Artemis", but
"Thrawn: Alliances" is not "Thrawn". Authors by family name: "Cline, Ernest"
is "Ernest Cline".
"""

from __future__ import annotations

import functools
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from typing import Any

KINDS = ("audiobook", "ebook", "comic", "magazine")
_BRACKETS = re.compile(r"\(([^)]*)\)|\[([^\]]*)\]")
_A_NOVEL = re.compile(r"[\s:,.\-–—]*\ba novel\s*$", re.I)
_ARTICLES = ("the", "a", "an")


def _fold(text: str) -> str:
    if text.isascii():  # most titles: nothing to take apart
        return text.lower().replace("&", " and ")
    t = unicodedata.normalize("NFKD", text)
    return "".join(c for c in t if not unicodedata.combining(c)).lower().replace("&", " and ")


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(text))


# Titles and names are compared many times a page (every card of the All
# tab, each sort): each is worked out once and remembered.
@functools.lru_cache(maxsize=65_536)
def title_key(title: str | None) -> str:
    """The title as compared. Brackets without a colon go (a series name, an
    ISBN, "(Forward collection)"); a bracket with a colon names the book
    ("(Book III: Lesser Evil)") and stays. A trailing "A Novel" goes. A title
    with no Latin letters is kept as written, lower case."""
    if not title:
        return ""

    def bracket(m: re.Match) -> str:
        inner = m.group(1) if m.group(1) is not None else m.group(2)
        return f" {inner} " if ":" in inner else " "

    body = _A_NOVEL.sub("", _BRACKETS.sub(bracket, title).strip())
    ws = _words(body)
    if len(ws) > 1 and ws[0] in _ARTICLES:
        ws = ws[1:]
    return " ".join(ws) if ws else title.strip().casefold()


@functools.lru_cache(maxsize=16_384)
def author_key(name: str | None) -> str:
    """The first author's family name: "Ernest Cline", "Cline, Ernest" and
    "Cline, Ernest; Someone, Else" are all "cline"."""
    if not name:
        return ""
    first = re.split(r"\s*(?:;|&|\band\b)\s*", name.strip(), maxsplit=1)[0]
    n = _fold(first)
    if "," in n:
        n = n.split(",", 1)[0]
    n = re.sub(r"\b(jr|sr|ii|iii|iv|phd|md)\b\.?", " ", n)
    ws = re.findall(r"[a-z0-9]+", n)
    return ws[-1] if ws else ""


@functools.lru_cache(maxsize=16_384)
def display_author(name: str | None) -> str | None:
    """Names as people write them: "Cline, Ernest" is "Ernest Cline", and
    "Marrs, Jim; Dolan, Richard M." is "Jim Marrs, Richard M. Dolan". A list
    Audiobookshelf already joined ("Andy Weir, Ernest Cline") is left alone."""
    if not name:
        return name

    def flipped(part: str) -> str:
        family, _, given = (p.strip() for p in part.partition(","))
        if given and family and " " not in family and "," not in given:
            return f"{given} {family}"
        return part.strip()

    parts = [p for p in re.split(r"\s*(?:;|&)\s*", name) if p.strip()]
    return ", ".join(flipped(p) for p in parts) or name


@functools.lru_cache(maxsize=65_536)
def isbn_key(isbn: str | None) -> str:
    """An ISBN as 13 digits (an ISBN-10 converted), or "" when it isn't one."""
    digits = re.sub(r"[^0-9Xx]", "", isbn or "").upper()
    if len(digits) == 10 and digits[:9].isdigit():
        core = "978" + digits[:9]
        check = (10 - sum((3 if i % 2 else 1) * int(d) for i, d in enumerate(core)) % 10) % 10
        return core + str(check)
    if len(digits) == 13 and digits.isdigit():
        return digits
    return ""


def group_key(card: dict) -> str:
    """Which book a card is: its title and author, or (no title) the card itself."""
    t = title_key(card.get("title"))
    if not t:
        return f"id:{card.get('kind', 'book')}:{card.get('id')}"
    return f"{t}|{author_key(card.get('author'))}"


_ISBNISH = re.compile(r"^[\dXx\- ]{9,17}$")


@functools.lru_cache(maxsize=65_536)
def clean_title(title: str | None) -> str | None:
    """A title for the screen: without an ISBN or a "(... collection)" tag in
    brackets, or a trailing ": A Novel"."""
    if not title:
        return title

    def bracket(m: re.Match) -> str:
        inner = (m.group(1) if m.group(1) is not None else m.group(2)).strip()
        if _ISBNISH.match(inner) or inner.lower().endswith("collection"):
            return ""
        return m.group(0)

    out = _BRACKETS.sub(bracket, title)
    out = _A_NOVEL.sub("", out)
    out = re.sub(r"\s{2,}", " ", out).strip(" -:,")
    return out or title


def kinds(card: dict) -> set[str]:
    if card.get("kind") in ("comic", "magazine"):
        return {card["kind"]}
    out = set()
    if card.get("has_audio"):
        out.add("audiobook")
    if card.get("ebook_format"):
        out.add("ebook")
    return out


def group(cards: list[dict], chosen: dict[str, str] | None = None) -> list[dict]:
    """Cards of the same book folded into one, in the order first seen.

    Copies are the same book when their title and author match, or when they
    share an ISBN. A comic or magazine joins a book only when its title (two
    words or more) matches exactly one book's; otherwise it stands alone.

    The card shown is the copy the person picked (`chosen`, by book key),
    else the one with the latest progress, else the first. It carries `key`
    (the book's key), `formats` (the kinds the library has, in KINDS order)
    and `versions` (every copy's id and kind)."""
    chosen = chosen or {}
    groups: list[list[dict]] = []
    keys: list[str] = []
    by_key: dict[str, int] = {}
    by_isbn: dict[str, int] = {}
    by_title: dict[str, list[int]] = {}
    loose: list[dict] = []
    for c in cards:
        if c.get("kind") in ("comic", "magazine"):
            loose.append(c)
            continue
        key = group_key(c)
        isbn = isbn_key(c.get("isbn"))
        at = by_key.get(key)
        if at is None and isbn:
            at = by_isbn.get(isbn)
        if at is None:
            at = len(groups)
            groups.append([])
            keys.append(key)
            title = title_key(c.get("title"))
            if title:
                by_title.setdefault(title, []).append(at)
        groups[at].append(c)
        by_key.setdefault(key, at)
        if isbn:
            by_isbn.setdefault(isbn, at)
    for c in loose:
        title = title_key(c.get("title"))
        books = by_title.get(title) or []
        if len(title.split()) >= 2 and len(books) == 1:
            groups[books[0]].append(c)
        else:
            groups.append([c])
            keys.append(group_key(c))
    out = []
    for key, members in zip(keys, groups, strict=True):
        picked = chosen.get(key)
        lead = next((c for c in members if c["id"] == picked and c.get("source") != "kavita"), None)
        if lead is None and len(members) == 1:
            lead = members[0]
        elif lead is None:
            lead = max(
                members,
                key=lambda c: ((c.get("progress") or {}).get("last_update") or 0, -members.index(c)),
            )
        found = set().union(*(kinds(c) for c in members))
        out.append(
            {
                **lead,
                "key": key,
                "formats": [k for k in KINDS if k in found],
                "versions": [
                    {"id": c["id"], "kind": c.get("kind", "book"), "source": c.get("source", "abs")}
                    for c in members
                ],
            }
        )
    return out


class TimedCache:
    """A few seconds of memory per person, so paging through the All view
    doesn't read every library from Audiobookshelf each time.

    Kept in the order things were put, so making room drops the oldest at
    once, however full it is (a whole library's worth of age-rating checks
    goes through limits._checked on one page)."""

    def __init__(self, seconds: float = 60.0, size: int = 64) -> None:
        self.seconds = seconds
        self.size = size
        self._data: OrderedDict[Any, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any:
        hit = self._data.get(key)
        if hit and time.monotonic() - hit[0] < self.seconds:
            return hit[1]
        return None

    def put(self, key: Any, value: Any) -> None:
        with self._lock:
            self._data.pop(key, None)
            while len(self._data) >= self.size:
                self._data.popitem(last=False)
            self._data[key] = (time.monotonic(), value)

    def drop(self, key: Any = None) -> None:
        with self._lock:
            if key is None:
                self._data.clear()
            else:
                self._data.pop(key, None)
