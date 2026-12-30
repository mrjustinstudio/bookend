"""Age ratings: Kids, Teen or Adult for every title, from what the sources say.

Each person can have a highest rating (Users page); titles above it are
hidden from them everywhere (services/limits.py). A title's rating is worked
out from what each source says about it:

- Audiobookshelf: the book's explicit flag, and its genres and tags.
- Open Library: the book's subjects (looked up in the background).
- Google Books: its maturity rating (only with a Google Books key).
- Kavita: the comic series' age rating (read in the background).
- Navidrome: the album's or song's explicit or clean tag.

The standards (which Kavita rating, which words, what an explicit flag
means) are an admin's to change on the Ratings page; the defaults are here.
The strictest rating any source gives wins, and a rating an admin sets by
hand beats them all. A title no source can rate is unrated: an admin chooses
whether unrated titles show to people with a highest rating (not at first).
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Setting, TitleRating
from ..words import keep, tr

log = logging.getLogger(__name__)

LEVELS = ("kids", "teen", "adult")
NAMES = {"kids": keep("Kids"), "teen": keep("Teen"), "adult": keep("Adult")}
RANK = {level: n for n, level in enumerate(LEVELS)}
# Where each kind's unrated titles are counted.
AREAS = {"book": "books", "podcast": "podcasts", "comic": "comics", "music": "music"}

# Kavita's age ratings (its AgeRating numbers and names). 0 and 1 say
# nothing; -1 is only used for Kavita's own restricted profiles.
KAVITA = {
    0: keep("Unknown"),
    1: keep("Rating Pending"),
    2: keep("Early Childhood"),
    3: keep("Everyone"),
    4: "G",
    5: keep("Everyone 10+"),
    6: "PG",
    7: keep("Kids to Adults"),
    8: keep("Teen"),
    9: "MA15+",
    10: keep("Mature 17+"),
    11: "M",
    12: "R18+",
    13: keep("Adults Only 18+"),
    14: "X18+",
}
KAVITA_RATED = tuple(range(2, 15))

DEFAULT_RULES: dict[str, Any] = {
    "kavita": {
        "2": "kids",
        "3": "kids",
        "4": "kids",
        "5": "kids",
        "6": "kids",
        "7": "kids",
        "8": "teen",
        "9": "teen",
        "10": "adult",
        "11": "adult",
        "12": "adult",
        "13": "adult",
        "14": "adult",
    },
    # Audiobookshelf's explicit flag, Google Books' "MATURE", and
    # Navidrome's explicit and clean tags.
    "explicit": "adult",
    "google_mature": "adult",
    "music_explicit": "teen",
    "music_clean": "kids",
    # Words in genres, tags and subjects. A longer phrase is read first, so
    # "Young Adult" counts as teen, not as "adult".
    "words": {
        "kids": [
            "juvenile fiction",
            "juvenile literature",
            "juvenile nonfiction",
            "children's fiction",
            "children's literature",
            "children's books",
            "children's stories",
            "children's audiobooks",
            "children's poetry",
            "kids",
            "picture books",
            "board books",
            "middle grade",
            "early readers",
        ],
        "teen": ["young adult", "young adult fiction", "teen", "teens", "teen fiction", "ya"],
        "adult": [
            "adult",
            "adults only",
            "new adult",
            "erotica",
            "erotic",
            "erotic fiction",
            "erotic stories",
            "explicit",
            "bdsm",
            "smut",
            "sexual dominance and submission",
        ],
    },
}
DEFAULT_UNRATED = {"books": False, "podcasts": False, "comics": False, "music": False}

# Each source, in the order the Ratings page shows them.
SOURCES = {
    "abs_explicit": keep("Audiobookshelf explicit flag"),
    "abs_words": keep("Audiobookshelf genres and tags"),
    "openlibrary": keep("Open Library subjects"),
    "google": "Google Books",
    "kavita": keep("Kavita age rating"),
    "navidrome": "Navidrome",
}

SETTING_KEY = "ratings"
MAX_WORDS = 200
MAX_WORD = 60

# Moves on whenever ratings or the standards change, so answers kept
# elsewhere (limits' per-book checks) are worked out again.
_version = 0


def version() -> int:
    return _version


def changed() -> None:
    global _version
    _version += 1


# --- the standards -------------------------------------------------------------


def _clean_level(value: Any) -> str | None:
    return value if value in RANK else None


def clean_rules(rules: Any) -> dict:
    """The standards with anything odd put back to the defaults."""
    rules = rules if isinstance(rules, dict) else {}
    out: dict[str, Any] = {}
    kavita = rules.get("kavita") if isinstance(rules.get("kavita"), dict) else {}
    out["kavita"] = {
        str(n): _clean_level(kavita.get(str(n), DEFAULT_RULES["kavita"][str(n)])) for n in KAVITA_RATED
    }
    for key in ("explicit", "google_mature", "music_explicit", "music_clean"):
        out[key] = _clean_level(rules.get(key, DEFAULT_RULES[key])) if key in rules else DEFAULT_RULES[key]
    words = rules.get("words") if isinstance(rules.get("words"), dict) else DEFAULT_RULES["words"]
    out["words"] = {}
    for level in LEVELS:
        got = words.get(level, DEFAULT_RULES["words"][level])
        seen: list[str] = []
        for w in got if isinstance(got, list) else []:
            w = _normal(str(w))[:MAX_WORD].strip()
            if w and w not in seen:
                seen.append(w)
        out["words"][level] = seen[:MAX_WORDS]
    return out


def standards(db: Session) -> dict:
    """{"rules": ..., "unrated": {"books": bool, "podcasts": bool, "comics": bool, "music": bool}}"""
    row = db.get(Setting, SETTING_KEY)
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    unrated = data.get("unrated") if isinstance(data.get("unrated"), dict) else {}
    return {
        "rules": clean_rules(data.get("rules", DEFAULT_RULES)),
        "unrated": {area: bool(unrated.get(area, False)) for area in DEFAULT_UNRATED},
    }


def save_standards(db: Session, rules: dict | None = None, unrated: dict | None = None) -> dict:
    now = standards(db)
    if rules is not None:
        now["rules"] = clean_rules(rules)
    if unrated is not None:
        now["unrated"] = {area: bool(unrated.get(area, now["unrated"][area])) for area in DEFAULT_UNRATED}
    row = db.get(Setting, SETTING_KEY) or Setting(key=SETTING_KEY)
    row.value = json.dumps(now)
    db.merge(row)
    db.commit()
    changed()
    return now


# --- what each source says -----------------------------------------------------


def _normal(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9'+]+", " ", text.lower().replace("\u2019", "'")).split())


# The words of each set of rules, longest first, and what each run of
# genres and tags said under them: a library's books share a few genres, so
# a page of a big library works each out once (cleared when it grows large).
_phrases: dict[tuple, list[tuple[str, str]]] = {}
_said: dict[tuple, tuple[str | None, list[str]]] = {}
_REMEMBER = 20_000


def _phrases_of(rules: dict) -> tuple[tuple, list[tuple[str, str]]]:
    words = rules["words"]
    key = tuple((level, tuple(words.get(level, []))) for level in LEVELS)
    phrases = _phrases.get(key)
    if phrases is None:
        phrases = sorted(
            ((f" {w} ", level) for level in LEVELS for w in words.get(level, [])),
            key=lambda p: -len(p[0]),
        )
        if len(_phrases) > 32:
            _phrases.clear()
        _phrases[key] = phrases
    return key, phrases


def words_say(texts: Iterable[str], rules: dict) -> tuple[str | None, list[str]]:
    """The strictest level the words give, and the words that gave it.
    Each genre, tag or subject is read longest phrase first, so a phrase
    inside a longer one ("adult" in "young adult") isn't counted again."""
    texts = tuple(str(t) for t in texts)
    rules_key, phrases = _phrases_of(rules)
    known = _said.get((rules_key, texts))
    if known is not None:
        return known[0], list(known[1])
    best: str | None = None
    hits: dict[str, list[str]] = {level: [] for level in LEVELS}
    for text in texts:
        line = f" {_normal(text)} "
        for needle, level in phrases:
            if needle in line:
                line = line.replace(needle, " | ")
                if text not in hits[level]:
                    hits[level].append(text)
                if best is None or RANK[level] > RANK[best]:
                    best = level
    found = (best, (hits[best] if best else []))
    if len(_said) >= _REMEMBER:
        _said.clear()
    _said[(rules_key, texts)] = (found[0], list(found[1]))
    return found


def says(signals: dict, rules: dict) -> dict[str, dict]:
    """What each source with something to say says: {source: {"said": the
    source's own words, "rating": level or None}}."""
    out: dict[str, dict] = {}
    if "abs_explicit" in signals:
        explicit = bool(signals["abs_explicit"])
        out["abs_explicit"] = {
            "said": tr("Explicit") if explicit else tr("Not marked explicit"),
            "rating": rules["explicit"] if explicit else None,
        }
    for source in ("abs_words", "openlibrary"):
        if source in signals:
            texts = [t for t in signals[source] or [] if isinstance(t, str)]
            level, hits = words_say(texts, rules)
            if texts or source == "abs_words":
                out[source] = {
                    "said": ", ".join(hits) if hits else (", ".join(texts[:6]) if texts else tr("Nothing")),
                    "rating": level,
                }
    if "google" in signals:
        value = str(signals["google"] or "")
        out["google"] = {
            "said": tr("Mature") if value == "MATURE" else (tr("Not mature") if value else tr("Not found")),
            "rating": rules["google_mature"] if value == "MATURE" else None,
        }
    if "kavita" in signals:
        try:
            n = int(signals["kavita"])
        except (TypeError, ValueError):
            n = 0
        out["kavita"] = {"said": tr(KAVITA.get(n, "Unknown")), "rating": rules["kavita"].get(str(n))}
    if "navidrome" in signals:
        value = str(signals["navidrome"] or "")
        rating = {"explicit": rules["music_explicit"], "clean": rules["music_clean"]}.get(value)
        out["navidrome"] = {"said": value.capitalize() if value else tr("No tag"), "rating": rating}
    return out


def decide(said: dict[str, dict], manual: str | None) -> dict:
    """The rating Bookend uses: one set by hand, else the strictest a source
    gives, else none (unrated). "disagree": the sources give different ones."""
    given = {s["rating"] for s in said.values() if s.get("rating")}
    strictest = max(given, key=RANK.__getitem__) if given else None
    manual = _clean_level(manual)
    return {
        "rating": manual or strictest,
        "by_hand": manual is not None,
        "from_sources": strictest,
        "disagree": len(given) > 1,
    }


def stored_sources(row: TitleRating | None) -> dict:
    if row is None:
        return {}
    try:
        data = json.loads(row.sources or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def book_signals(item: dict, stored: dict | None = None) -> dict:
    """What Audiobookshelf's item says, with what outside sources said."""
    media = item.get("media") or {}
    metadata = media.get("metadata") or {}
    texts = [g for g in metadata.get("genres") or [] if isinstance(g, str)]
    texts += [t for t in media.get("tags") or [] if isinstance(t, str)]
    out: dict[str, Any] = {"abs_explicit": bool(metadata.get("explicit")), "abs_words": texts}
    for key in ("openlibrary", "google"):
        if stored and key in stored:
            out[key] = stored[key]
    return out


def podcast_signals(item: dict) -> dict:
    """What Audiobookshelf says about a podcast: its feed's explicit flag,
    genres and tags."""
    signals = book_signals(item)
    return {"abs_explicit": signals["abs_explicit"], "abs_words": signals["abs_words"]}


def comic_signals(stored: dict | None) -> dict:
    return {"kavita": stored["kavita"]} if stored and "kavita" in stored else {}


def signals_of(kind: str, live: dict | None, stored: dict) -> dict:
    """What the sources say about a title of ``kind`` (``live``: what
    Audiobookshelf or Navidrome says now; ``stored``: what was looked up)."""
    if kind == "book":
        return book_signals(live or {}, stored)
    if kind == "podcast":
        return podcast_signals(live or {})
    if kind == "comic":
        return comic_signals(stored)
    return dict(live or {})


class Book:
    """Kept ratings, read once (for one person's one request)."""

    def __init__(self, db: Session):
        self.db = db
        self._rows: dict[str, dict[str, tuple[dict, str | None]]] = {}
        self._standards: dict | None = None

    @property
    def standards(self) -> dict:
        if self._standards is None:
            self._standards = standards(self.db)
        return self._standards

    def kept(self, kind: str) -> dict[str, tuple[dict, str | None]]:
        if kind not in self._rows:
            rows = self.db.scalars(select(TitleRating).where(TitleRating.kind == kind))
            self._rows[kind] = {r.ref: (stored_sources(r), r.manual) for r in rows}
        return self._rows[kind]

    def rating(self, kind: str, ref: str, live: dict | None = None) -> str | None:
        """The rating of one title. ``live``: what Audiobookshelf or
        Navidrome says about it now."""
        stored, manual = self.kept(kind).get(str(ref), ({}, None))
        return decide(says(signals_of(kind, live, stored), self.standards["rules"]), manual)["rating"]


# --- ratings set by hand -------------------------------------------------------


def set_by_hand(
    db: Session, kind: str, refs: list[str], rating: str | None, by: str, titles: dict[str, str] | None = None
) -> int:
    """Set (or, with None, clear) the rating of each title; how many changed."""
    rating = _clean_level(rating)
    now = int(time.time())
    n = 0
    for ref in refs:
        row = db.get(TitleRating, (kind, str(ref)))
        if row is None:
            if rating is None:
                continue
            row = TitleRating(kind=kind, ref=str(ref), sources="{}")
            db.add(row)
        if titles and titles.get(str(ref)):
            row.title = titles[str(ref)][:500]
        row.manual, row.manual_by, row.manual_at = rating, (by if rating else None), now
        n += 1
    db.commit()
    changed()
    log.info("Ratings: %s set %d %s title(s) to %s", by, n, kind, rating or "the sources' rating")
    return n


def keep_sources(db: Session, kind: str, ref: str, title: str, **found: Any) -> TitleRating:
    """Remember what outside sources said about a title (None: forget it)."""
    row = db.get(TitleRating, (kind, str(ref)))
    if row is None:
        row = TitleRating(kind=kind, ref=str(ref), sources="{}")
        db.add(row)
    data = stored_sources(row)
    for key, value in found.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    row.sources = json.dumps(data)
    row.title = (title or row.title or "")[:500]
    return row


def explain(kind: str, ref: str, live: dict | None, row: TitleRating | None, rules: dict) -> dict:
    """One title for the Ratings page: what each source says, and the rating
    Bookend uses."""
    said = says(signals_of(kind, live, stored_sources(row)), rules)
    chosen = decide(said, row.manual if row else None)
    return {
        "sources": [{"source": s, "name": tr(SOURCES[s]), **said[s]} for s in SOURCES if s in said],
        **chosen,
        "set_by": row.manual_by if row and row.manual else None,
        "looked_at": row.looked_at if row else None,
    }
