"""What each person may see.

An admin turns kinds on and off for each person on the Users page:
audiobooks, ebooks, podcasts, comics and music. A kind whose server isn't
connected (comics need Kavita, music needs Navidrome) is hidden from
everyone; podcasts show once Audiobookshelf has a podcast library.

Every list and page that shows books goes through ``Limits``: a book with an
audiobook and an ebook shows as just the ebook to someone who doesn't see
audiobooks, and a book with nothing left they may see isn't shown at all.
The person's Audiobookshelf client carries their limits (``abs_.limits``),
so the library code finds them wherever it makes cards; a client made with
an admin key carries none and sees everything.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Account, Connection
from ..words import keep, tr
from . import ratings
from .versions import TimedCache

KINDS = ("audiobooks", "ebooks", "podcasts", "comics", "music")
BOOK_KINDS = frozenset({"audiobooks", "ebooks"})
# The connection each kind needs (audiobooks and ebooks come from
# Audiobookshelf, which everyone signs in with, and so do podcasts).
NEEDS = {"comics": "kavita", "music": "navidrome"}
# What someone gets for a kind an admin hasn't turned on for them.
TURNED_OFF = {
    "audiobooks": keep("Audiobooks aren't turned on for you. An admin can turn them on."),
    "ebooks": keep("Ebooks aren't turned on for you. An admin can turn them on."),
    "podcasts": keep("Podcasts aren't turned on for you. An admin can turn them on."),
    "comics": keep("Comics aren't turned on for you. An admin can turn them on."),
    "music": keep("Music isn't turned on for you. An admin can turn it on."),
}

# Whether someone may open one book, kept a while (audio is asked for in
# many small pieces, and each would otherwise read the book again).
_checked = TimedCache(600.0, size=20_000)


def ready_kinds(db: Session) -> set[str]:
    """The kinds whose server is connected."""
    return {k for k in KINDS if k not in NEEDS or db.get(Connection, NEEDS[k]) is not None}


def kinds_for(db: Session, account: Account) -> list[str]:
    """The kinds this person sees: the ones an admin lets them see, whose
    server is connected, in KINDS order."""
    ready = ready_kinds(db)
    return [k for k in account.allowed_kinds if k in ready]


class Limits:
    """One person's limits, for one request: the kinds they see and the
    highest age rating (None: no limit)."""

    def __init__(
        self, account_id: int, kinds: frozenset[str], max_rating: str | None = None, db: Session | None = None
    ):
        self.account_id = account_id
        self.kinds = kinds
        self.max_rating = max_rating if max_rating in ratings.RANK and max_rating != "adult" else None
        self._ratings = ratings.Book(db) if (db is not None and self.max_rating) else None

    @property
    def rated(self) -> bool:
        """Whether a highest rating hides titles from them."""
        return self._ratings is not None

    @property
    def books_limited(self) -> bool:
        """Whether some of Audiobookshelf's books may be hidden from them."""
        return not BOOK_KINDS <= self.kinds or self.rated

    @property
    def hides_items(self) -> bool:
        """Whether some of Audiobookshelf's items (books or podcasts) may be
        hidden from them."""
        return self.books_limited or "podcasts" not in self.kinds

    @property
    def key(self) -> tuple:
        """What their answers depend on, for keeping answers a while."""
        return (self.account_id, self.kinds, self.max_rating, ratings.version())

    def unrated(self) -> Limits:
        """The same person with no highest rating: what they'd see if age
        ratings didn't hide anything (to tell "above your rating" from "not
        there")."""
        return Limits(self.account_id, self.kinds)

    def rating_hides_book(self, card: dict, item: dict | None = None) -> bool:
        """Whether only the age rating hides this book from them."""
        return self.rated and self.book(card, item) is None and self.unrated().book(card, item) is not None

    def sees(self, kind: str) -> bool:
        return kind in self.kinds

    def allows(self, kind: str, ref: str, live: dict | None = None) -> bool:
        """Whether a title's age rating lets them see it ("book", "comic" or
        "music"; ``live``: what Audiobookshelf or Navidrome says now)."""
        if self._ratings is None:
            return True
        rating = self._ratings.rating(kind, str(ref), live)
        if rating is None:
            return self._ratings.standards["unrated"][ratings.AREAS[kind]]
        return ratings.RANK[rating] <= ratings.RANK[self.max_rating]

    def book(self, card: dict, item: dict | None = None) -> dict | None:
        """A book card (made from Audiobookshelf's ``item``) as they may see
        it: without the kinds they don't see, or None when nothing is left
        (or its rating is above their highest)."""
        if not self.books_limited:
            return card
        audio = bool(card.get("has_audio")) and "audiobooks" in self.kinds
        ebook = bool(card.get("ebook_format")) and "ebooks" in self.kinds
        if not audio and not ebook:
            return None
        if self.rated and not self.allows("book", card.get("id") or "", item):
            return None
        if card.get("id"):
            _checked.put((*self.key, str(card["id"]), SEEN), True)
        out = dict(card)
        if card.get("has_audio") and not audio:
            out.update({"has_audio": False, "duration": 0.0, "chapters": [], "narrator": None})
            if out.get("progress"):
                out["progress"] = {**out["progress"], "fraction": 0.0, "current_time": 0.0}
        if card.get("ebook_format") and not ebook:
            out.update({"ebook_format": None, "ebook": None})
            if out.get("progress"):
                out["progress"] = {**out["progress"], "ebook_fraction": 0.0, "ebook_location": None}
        return out

    def podcast(self, show_id: str, item: dict | None = None) -> bool:
        """Whether they may hear a podcast (``item``: Audiobookshelf's item
        for it, whose explicit flag, genres and tags rate it)."""
        ok = "podcasts" in self.kinds and self.allows("podcast", str(show_id), item)
        if ok:
            _checked.put((*self.key, str(show_id), SEEN), True)
        return ok

    def checks(self, kind: str) -> bool:
        """Whether an item must be read to tell if they may have it as
        ``kind``: some are hidden from them by rating, or the item could be
        of a kind they don't see (a podcast, for someone without podcasts)."""
        if kind == "podcasts":
            return self.rated or not BOOK_KINDS <= self.kinds
        return self.books_limited or "podcasts" not in self.kinds

    def pairs(self, cards: list[tuple[dict, dict]]) -> list[dict]:
        """Cards made from (card, item) pairs, as they may see them."""
        return [c for c in (self.book(c, i) for c, i in cards) if c is not None]

    def comic(self, series_id: Any) -> bool:
        """Whether they may see a Kavita series."""
        return "comics" in self.kinds and self.allows("comic", str(series_id))

    def comics(self, cards: list[dict]) -> list[dict]:
        """Comic cards they may see: a series, or a reading order (several
        series as one card) with the series they may see left in it."""
        if not self.rated:
            return cards
        out = []
        for c in cards:
            if c.get("order"):
                every = c.get("series_ids") or []
                ids = [sid for sid in every if self.comic(sid)]
                if ids:
                    seen = {**c, "series_ids": ids}
                    if len(ids) < len(every):  # its picture and count were the whole order's
                        seen.update({"cover": f"/api/comics/series/{ids[0]}/cover", "issues": len(ids)})
                    out.append(seen)
            elif self.comic(c.get("id")):
                out.append(c)
        return out


def limits_for(db: Session, account: Account) -> Limits:
    return Limits(account.id, frozenset(kinds_for(db, account)), account.max_rating, db)


def of(abs_: Any) -> Limits | None:
    """The limits a person's Audiobookshelf client carries (None: an admin
    key's client, which sees everything)."""
    return getattr(abs_, "limits", None)


def book(abs_: Any, card: dict, item: dict | None = None) -> dict | None:
    limits = of(abs_)
    return card if limits is None else limits.book(card, item)


def hidden() -> HTTPException:
    """What someone gets for an item they may not have as this kind (a
    podcast asked for as a book, say): the same as one that isn't there."""
    return HTTPException(status_code=404, detail=tr("Not found in Audiobookshelf."))


# A title above the person's highest age rating says so, and never "not
# found" (DESIGN-RULES A3.7). The apps tell it apart by this text and 403.
ABOVE_RATING = keep("This title is above your profile's age rating.")


def above_rating() -> HTTPException:
    return HTTPException(status_code=403, detail=tr(ABOVE_RATING))


def turned_off(kind: str) -> HTTPException:
    return HTTPException(status_code=403, detail=tr(TURNED_OFF[kind]))


def require(abs_: Any, item_id: str, kind: str) -> None:
    """Stop here (403 or 404) unless they may have this item as ``kind``
    (audiobooks, ebooks, or podcasts for a podcast). Reads the item from
    Audiobookshelf only when some are hidden from them, and keeps the
    answer a while."""
    limits = of(abs_)
    if limits is None:
        return
    if kind not in limits.kinds:
        raise turned_off(kind)
    if not limits.checks(kind):
        return
    key = (*limits.key, item_id, kind)
    ok = _checked.get(key)
    if ok is None:
        item = abs_.get(f"/api/items/{item_id}") or {}
        ok = may(limits, item, kind)
        if not ok and limits.rated and may(limits.unrated(), item, kind):
            ok = "rating"
        _checked.put(key, ok)
    if ok == "rating":
        raise above_rating()
    if not ok:
        raise hidden()


# The key part for "may see this item in some way" answers (require_seen).
SEEN = "seen"


def require_seen(abs_: Any, item_id: str) -> None:
    """Stop here (403 above their rating, else 404) unless they may see this
    Audiobookshelf item in some way: a book as an audiobook or an ebook, or a
    podcast. For what isn't a file but still shows the item: its cover, a
    cover search, a problem report, their own place in it. A list they were
    shown has already said yes for each card (Limits.book), so a page of
    covers costs no reads."""
    limits = of(abs_)
    if limits is None or not limits.hides_items:
        return
    key = (*limits.key, item_id, SEEN)
    ok = _checked.get(key)
    if ok is None:
        item = abs_.get(f"/api/items/{item_id}") or {}
        ok = _sees(limits, item)
        if not ok and limits.rated and _sees(limits.unrated(), item):
            ok = "rating"
        _checked.put(key, ok)
    if ok == "rating":
        raise above_rating()
    if not ok:
        raise hidden()


def _sees(limits: Limits, item: dict) -> bool:
    return any(may(limits, item, kind) for kind in ("audiobooks", "ebooks", "podcasts"))


def is_podcast(item: dict) -> bool:
    return (item.get("mediaType") or "book") == "podcast"


def may(limits: Limits, item: dict, kind: str) -> bool:
    """Whether they may have Audiobookshelf's ``item`` as ``kind``."""
    if not item.get("id"):
        return False
    if kind == "podcasts":
        return is_podcast(item) and limits.podcast(item["id"], item)
    if is_podcast(item):
        return False
    from .library import card  # here: library imports this module

    seen = limits.book(card(item, {}), item)
    return bool(seen) and bool(seen.get("has_audio") if kind == "audiobooks" else seen.get("ebook_format"))


def forget() -> None:
    _checked.drop()
