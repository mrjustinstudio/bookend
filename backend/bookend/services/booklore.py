"""Moving over from BookLore, or Grimmory (its community fork), which keep
the same data (MOVING-OVER.md; what each holds is in the shared notes,
"bookend-booklore-import-note.md").

One person at a time: Bookend signs in to BookLore as them, with the user
name and password they type, reads their books (each comes with their own
status, place and shelves) and their bookmarks, and forgets the password and
BookLore's sign-in straight away. Bookend only reads: nothing in BookLore
changes.

The address is set by an admin (on Users), so nobody can point Bookend's
server at other places on the network.

What's found waits in memory (WAIT_SECONDS) while the person looks it over;
nothing is saved until they say so. Then Bookend backs up its own database,
brings the books over and keeps what it replaced (an ImportRun), so the move
can be undone. Running it again brings only what's new: a place is only
written when BookLore's is newer than Bookend's.
"""

from __future__ import annotations

import csv
import difflib
import io
import ipaddress
import json
import logging
import secrets
import socket
import threading
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..api.bounds import BIGGEST, LAST_MS
from ..models import EbookBookmark, ImportRun, PersonalCollection, PersonalCollectionItem, Setting
from ..words import keep, tr, tr_n
from . import booklore_comics as comics_
from . import bookmarks as bookmarks_
from . import collections, library, versions
from . import limits as limits_
from .abs import AbsAuthError, AbsClient, AbsError
from .chapters import clean_asin
from .everything import book_items

log = logging.getLogger(__name__)

SOURCE = "booklore"
ADDRESS_KEY = "move_over.booklore_address"
# The way out to BookLore: None (the network) except in tests.
transport: httpx.BaseTransport | None = None
TIMEOUT = httpx.Timeout(60.0, connect=10.0)
MAX_BOOKS = 50_000
# Bookmarks are asked for one book at a time: only for books they've opened, and this many at most.
MAX_BOOKMARK_BOOKS = 1_000
WAIT_SECONDS = 30 * 60
# Tries to sign in to BookLore through Bookend, per person.
MAX_LOOKS = 10
LOOK_WINDOW = 10 * 60
MAX_CHOICES = 5
# How close two audiobook bookmarks must be to count as the same one.
SAME_BOOKMARK_SECONDS = 1.0
# Audiobooks whose tracks are read to place a later track's time.
MAX_TRACK_LOOKS = 300
# A collection's note when the move-over makes it.
MADE_NOTE = keep("Brought over from BookLore")

NOT_BOOKLORE = keep("That address doesn't answer like BookLore or Grimmory. Check the address on Users.")
EBOOK_FORMATS = {"epub", "mobi", "azw3", "azw", "fb2"}
COMIC_FORMATS = {"cbz", "cbr", "cb7"}
# BookLore's file kinds, as Bookend's.
FILE_KINDS = {
    "EPUB": "ebook",
    "FB2": "ebook",
    "MOBI": "ebook",
    "AZW3": "ebook",
    "PDF": "pdf",
    "CBX": "comic",
    "AUDIOBOOK": "audio",
}
READING = {"READING", "RE_READING", "PAUSED", "PARTIALLY_READ"}
# Statuses Bookend has no word for: the place still comes across, the word doesn't.
STATUS_WORDS = {
    "PAUSED": keep("Paused"),
    "PARTIALLY_READ": keep("Partly read"),
    "WONT_READ": keep("Won't read"),
    "ABANDONED": keep("Gave up"),
}
STOPPED = {"WONT_READ", "ABANDONED"}


class Problem(Exception):
    """Something the person is told, with the answer's status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Missing(Problem):
    """BookLore has no such page (an older BookLore, or not BookLore at all)."""


def _now_ms() -> int:
    return int(time.time() * 1000)


# --- the address (set by an admin) -----------------------------------------------------


def _link_local(host: str) -> bool:
    """Whether the host is a link-local address (169.254.x.x, fe80::), where
    a cloud server keeps its own settings and keys; never a home server.
    Also in the old forms a browser still reads (2852039166, 0xA9FEA9FE)."""
    name = host.strip("[]")
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        try:
            ip = ipaddress.ip_address(socket.inet_aton(name))
        except OSError:
            return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_link_local or ip == ipaddress.ip_address("fd00:ec2::254")


def clean_address(text: str | None) -> str:
    """The address as kept: http(s), a host, maybe a port and a path; no
    sign-in in it. "" turns the move-over off."""
    text = (text or "").strip().rstrip("/")
    if not text:
        return ""
    try:
        url = httpx.URL(text)
    except httpx.InvalidURL:
        url = None
    if (
        url is None
        or url.scheme not in ("http", "https")
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
        or _link_local(url.host)
    ):
        raise Problem(
            tr("Type the address the way you open BookLore in a browser, like http://192.168.1.20:6060.")
        )
    return str(url)


def address(db: Session) -> str:
    row = db.get(Setting, ADDRESS_KEY)
    return row.value if row is not None else ""


def set_address(db: Session, text: str | None) -> str:
    value = clean_address(text)
    db.merge(Setting(key=ADDRESS_KEY, value=value))
    db.commit()
    return value


# --- reading BookLore ---------------------------------------------------------------


class Client:
    """BookLore's API, as one person. Only reads."""

    def __init__(self, base: str):
        self._http = httpx.Client(
            base_url=base,
            timeout=TIMEOUT,
            transport=transport,
            follow_redirects=False,
            headers={"accept": "application/json"},
        )
        self._token = ""

    def close(self) -> None:
        self._token = ""
        self._http.close()

    def _ask(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._http.request(method, path, **kwargs)
        except httpx.TimeoutException:
            raise Problem(tr("BookLore took too long to answer. Try again in a moment."), 504) from None
        except httpx.HTTPError:
            raise Problem(
                tr(
                    "Bookend couldn't reach BookLore at its address. Check that BookLore is running, and the"
                    " address on Users."
                ),
                502,
            ) from None

    @staticmethod
    def _json(r: httpx.Response) -> Any:
        if r.status_code == 404:
            raise Missing(tr(NOT_BOOKLORE), 502)
        if 300 <= r.status_code < 400:
            raise Problem(tr(NOT_BOOKLORE), 502)
        if r.status_code >= 400:
            raise Problem(
                tr("BookLore answered with an error ({status}). Try again later.", status=r.status_code), 502
            )
        try:
            return r.json()
        except ValueError:
            raise Problem(tr(NOT_BOOKLORE), 502) from None

    def sign_in(self, username: str, password: str) -> None:
        r = self._ask("POST", "/api/v1/auth/login", json={"username": username, "password": password})
        if r.status_code in (400, 401, 403):
            raise Problem(tr("BookLore didn't accept that user name and password."), 400)
        if r.status_code == 429:
            raise Problem(
                tr("BookLore says there were too many tries. Wait a few minutes and try again."), 429
            )
        data = self._json(r)
        token = data.get("accessToken") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise Problem(tr(NOT_BOOKLORE), 502)
        self._token = token

    def get(self, path: str, **params: Any) -> Any:
        r = self._ask("GET", path, params=params, headers={"authorization": f"Bearer {self._token}"})
        if r.status_code == 401:
            raise Problem(tr("BookLore ended the sign-in while Bookend was reading. Try again."), 502)
        return self._json(r)


def _opened(book: dict) -> bool:
    return bool(book.get("lastReadTime")) or any(
        isinstance(book.get(k), dict)
        for k in ("epubProgress", "pdfProgress", "cbxProgress", "audiobookProgress")
    )


def read(base: str, username: str, password: str) -> dict:
    """Everything of theirs Bookend can bring: their books (with status,
    place and shelves) and the bookmarks in the ones they've opened."""
    with closing(Client(base)) as c:
        c.sign_in(username, password)
        # Grimmory leaves the outside ids (ISBN and so on) off unless asked; BookLore ignores it.
        books = c.get("/api/v1/books", stripForListView="false")
        if not isinstance(books, list):
            raise Problem(tr(NOT_BOOKLORE), 502)
        books = [b for b in books if isinstance(b, dict) and b.get("id") is not None]
        too_many = max(0, len(books) - MAX_BOOKS)
        books = books[:MAX_BOOKS]
        # The books read most recently first: past MAX_BOOKMARK_BOOKS, bookmarks aren't asked for.
        opened = sorted(
            (b for b in books if _opened(b)), key=lambda b: _ms(b.get("lastReadTime")), reverse=True
        )
        marks: dict[str, list[dict]] = {}
        for b in opened[:MAX_BOOKMARK_BOOKS]:
            try:
                found = c.get(f"/api/v1/bookmarks/book/{int(b['id'])}")
            except Missing:
                break  # an older BookLore, without bookmarks
            except (TypeError, ValueError):
                continue
            if not isinstance(found, list):
                continue
            marks[str(b["id"])] = [m for m in found or [] if isinstance(m, dict)]
        unread = [str(b["id"]) for b in opened[MAX_BOOKMARK_BOOKS:]]
    return {"books": books, "bookmarks": marks, "too_many": too_many, "marks_unread": unread}


# --- what BookLore said, plainly --------------------------------------------------------


def _ms(value: Any) -> int:
    """A time BookLore sent (an ISO date, with or without a zone, or a
    number of seconds or milliseconds) in milliseconds; 0 when unknown."""
    if value is None or value == "":
        return 0
    if isinstance(value, int | float) and not isinstance(value, bool):
        if not 0 <= value <= LAST_MS:  # also NaN and infinity
            return 0
        return int(value if value > 1e11 else value * 1000)
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return 0
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return int(when.timestamp() * 1000)


def _fraction(p: dict) -> float:
    try:
        # BookLore counts 0 to 100.
        return round(max(0.0, min(1.0, float(p.get("percentage") or 0) / 100)), 4)
    except (TypeError, ValueError):
        return 0.0


def _int(value: Any) -> int | None:
    """A whole number BookLore sent, or None (also when SQLite can't hold it)."""
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if -BIGGEST <= number <= BIGGEST else None


def _cfi(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if text.startswith("epubcfi(") and len(text) <= 4000 else None


def _names(value: Any) -> list[str]:
    out = []
    for a in value or []:
        name = a.get("name") if isinstance(a, dict) else a
        if isinstance(name, str) and name.strip():
            out.append(name.strip())
    return out


def _path_parts(path: Any) -> list[str]:
    return [p for p in str(path or "").replace("\\", "/").casefold().split("/") if p]


def _stem(name: str) -> str:
    return name.rsplit(".", 1)[0] if "." in name else name


def _file_keys(f: dict) -> set[str]:
    """How a BookLore file's place on disk is compared with Audiobookshelf's
    (the last folders, and the file name without its ending)."""
    parts = _path_parts(f.get("filePath")) or _path_parts(
        f"{f.get('fileSubPath') or ''}/{f.get('fileName') or ''}"
    )
    if not parts:
        return set()
    keys = {"/".join(parts[-2:])}
    folders = parts[:-1]
    if folders:
        keys.add("/".join(folders[-2:]))
        keys.add("/".join([*folders[-2:], _stem(parts[-1])]))
    return {k for k in keys if "/" in k}


def entry(book: dict, marks: list[dict]) -> dict:
    """One BookLore book, as the move-over needs it."""
    md = book.get("metadata") if isinstance(book.get("metadata"), dict) else {}
    files = [
        f for f in [book.get("primaryFile"), *(book.get("alternativeFormats") or [])] if isinstance(f, dict)
    ]
    places = []
    ep = book.get("epubProgress")
    if isinstance(ep, dict) and (_cfi(ep.get("cfi")) or _fraction(ep)):
        places.append({"kind": "ebook", "cfi": _cfi(ep.get("cfi")), "fraction": _fraction(ep)})
    for key, kind in (("pdfProgress", "pdf"), ("cbxProgress", "comic")):
        p = book.get(key)
        page = _int(p.get("page")) if isinstance(p, dict) else None
        if page and page > 0:
            places.append({"kind": kind, "page": page, "fraction": _fraction(p)})
    ap = book.get("audiobookProgress")
    if isinstance(ap, dict) and ((_int(ap.get("positionMs")) or 0) > 0 or _fraction(ap)):
        places.append(
            {
                "kind": "audio",
                "ms": max(0, _int(ap.get("positionMs")) or 0),
                "track": _int(ap.get("trackIndex")),
                "fraction": _fraction(ap),
            }
        )
    kinds = list(
        dict.fromkeys(
            FILE_KINDS[t] for t in (str(f.get("bookType") or "").upper() for f in files) if t in FILE_KINDS
        )
    )
    page_kind = next((k for k in kinds if k in ("pdf", "comic")), "pdf")
    # How many pages: BookLore's count, or worked out from the place (page 50 at 25%: 200).
    pages = _int(md.get("pageCount")) or 0
    if pages <= 0:
        pages = next(
            (round(p["page"] / p["fraction"]) for p in places if p.get("page") and p["fraction"] > 0), 0
        )
    other = []
    for key, name in (("koreaderProgress", "KOReader"), ("koboProgress", "Kobo")):
        p = book.get(key)
        if isinstance(p, dict) and _fraction(p) and not places:
            other.append(tr("The {name} place ({percent}%)", name=name, percent=round(_fraction(p) * 100)))
    found_marks = []
    for m in marks:
        mark = {"title": str(m.get("title") or "").strip()[:300], "note": str(m.get("notes") or "")[:2000]}
        if _cfi(m.get("cfi")):
            found_marks.append({**mark, "kind": "ebook", "cfi": _cfi(m.get("cfi"))})
        elif (_int(m.get("pageNumber")) or 0) > 0:
            page = _int(m.get("pageNumber")) or 0
            fraction = round(min(1.0, page / pages), 4) if pages > 0 else 0.0
            found_marks.append({**mark, "kind": page_kind, "page": page, "fraction": fraction})
        elif m.get("positionMs") is not None:
            found_marks.append(
                {
                    **mark,
                    "kind": "audio",
                    "ms": max(0, _int(m.get("positionMs")) or 0),
                    "track": _int(m.get("trackIndex")),
                }
            )
    isbns = {versions.isbn_key(md.get("isbn13")), versions.isbn_key(md.get("isbn10"))} - {""}
    rating = _int(book.get("personalRating"))
    comic_md = md.get("comicMetadata") if isinstance(md.get("comicMetadata"), dict) else {}
    number = comic_md.get("issueNumber")
    if number in (None, ""):
        number = md.get("seriesNumber")
    return {
        "key": str(book.get("id")),
        "title": str(md.get("title") or book.get("title") or "").strip() or "Untitled",
        "authors": _names(md.get("authors")),
        "isbns": sorted(isbns),
        "asin": clean_asin(md.get("asin")) or clean_asin(md.get("audibleId")) or "",
        "file_keys": sorted({k for f in files for k in _file_keys(f)}),
        # For comics found in Kavita: the series, and the issue's number.
        "series": str(md.get("seriesName") or "").strip()[:300],
        "number": comics_.number_key(number),
        # The main file's kind first.
        "kinds": kinds,
        "status": str(book.get("readStatus") or "").upper(),
        "read_at": max(_ms(book.get("lastReadTime")), _ms(book.get("dateFinished"))),
        "finished_at": _ms(book.get("dateFinished")),
        "rating": rating if rating and rating > 0 else None,
        "shelves": sorted(
            {
                str(s.get("name")).strip()[:100]
                for s in book.get("shelves") or []
                if isinstance(s, dict) and str(s.get("name") or "").strip()
            }
        ),
        "places": places,
        "bookmarks": found_marks,
        "other": other,
    }


def has_something(e: dict) -> bool:
    """Whether a book has anything of the person's to bring (or to say didn't come)."""
    return bool(
        e["status"] in READING | STOPPED | {"READ"}
        or e["places"]
        or e["shelves"]
        or e["bookmarks"]
        or e["rating"]
        or e["other"]
    )


# --- finding each book in Bookend ---------------------------------------------------------


def _abs_keys(item: dict) -> set[str]:
    parts = _path_parts(item.get("path") or item.get("relPath"))
    if not parts:
        return set()
    if item.get("isFile"):
        folders = parts[:-1]
        return {"/".join([*folders[-2:], _stem(parts[-1])]), "/".join(parts[-2:])} if folders else set()
    return {"/".join(parts[-2:])} if len(parts) >= 2 else set()


@dataclass
class Book:
    """One book in Bookend the person can see, as matching needs it."""

    id: str
    title: str
    author: str
    has_audio: bool
    ebook_format: str
    duration: float
    library: str = ""
    # A comic issue in Kavita (booklore_comics): its series and chapter.
    comic: dict | None = None

    def out(self) -> dict:
        return {
            "item_id": self.id,
            "title": self.title,
            "author": self.author,
            "library": self.library,
            "source": "kavita" if self.comic else "abs",
        }


@dataclass
class Index:
    books: dict[str, Book] = field(default_factory=dict)
    by_isbn: dict[str, list[str]] = field(default_factory=dict)
    by_asin: dict[str, list[str]] = field(default_factory=dict)
    by_path: dict[str, list[str]] = field(default_factory=dict)
    by_title: dict[str, list[str]] = field(default_factory=dict)
    by_author: dict[str, list[str]] = field(default_factory=dict)
    title_keys: dict[str, str] = field(default_factory=dict)

    def add(self, card: dict, item: dict, library_name: str = "") -> None:
        md = (item.get("media") or {}).get("metadata") or {}
        b = Book(
            id=card["id"],
            title=card.get("title") or "Untitled",
            author=card.get("author") or "",
            has_audio=bool(card.get("has_audio")),
            ebook_format=str(card.get("ebook_format") or "").lower(),
            duration=float(card.get("duration") or 0),
            library=library_name,
        )
        self.books[b.id] = b
        self.title_keys[b.id] = versions.title_key(b.title)
        for akey in {versions.author_key(a) for a in b.author.split(",")} - {""}:
            self.by_author.setdefault(akey, []).append(b.id)
        for table, key in (
            (self.by_isbn, versions.isbn_key(md.get("isbn"))),
            (self.by_asin, clean_asin(md.get("asin"))),
            (self.by_title, versions.title_key(b.title)),
            *((self.by_path, k) for k in _abs_keys(item)),
        ):
            if key:
                table.setdefault(key, []).append(b.id)

    def _authors_agree(self, e: dict, b: Book) -> bool:
        ours = {versions.author_key(a) for a in b.author.split(",")} - {""}
        theirs = {versions.author_key(a) for a in e["authors"]} - {""}
        return bool(ours & theirs)

    def find(self, e: dict) -> tuple[list[str], str, bool]:
        """The Bookend books this is (more than one: other versions of it),
        how they were found, and whether that's sure."""
        for how, table, keys in (
            ("isbn", self.by_isbn, e["isbns"]),
            ("asin", self.by_asin, [e["asin"]] if e["asin"] else []),
            ("path", self.by_path, e["file_keys"]),
        ):
            ids = list(dict.fromkeys(i for k in keys for i in table.get(k, [])))
            if ids:
                return ids, how, True
        tkey = versions.title_key(e["title"])
        same = self.by_title.get(tkey, []) if tkey else []
        agree = [i for i in same if self._authors_agree(e, self.books[i])]
        if agree:
            return agree, "title", True
        near = list(same)
        if tkey:
            # Only books by the same author: a similar title by someone else isn't offered.
            theirs = {versions.author_key(a) for a in e["authors"]} - {""}
            matcher = difflib.SequenceMatcher(None, "", tkey)
            for i in dict.fromkeys(i for a in theirs for i in self.by_author.get(a, [])):
                other = self.title_keys.get(i, "")
                if not other or other == tkey:
                    continue
                matcher.set_seq1(other)
                if (
                    matcher.real_quick_ratio() >= 0.88
                    and matcher.quick_ratio() >= 0.88
                    and matcher.ratio() >= 0.88
                ):
                    near.append(i)
        return list(dict.fromkeys(near))[:MAX_CHOICES], "similar", False


def _add_comics(index: Index, issues: dict[str, dict], limits: limits_.Limits | None) -> None:
    """Kavita issues a look found, as books to match against (only series the
    person may see now)."""
    for item_id, issue in issues.items():
        if limits is not None and not limits.comic(issue["series_id"]):
            continue
        index.books[item_id] = Book(
            id=item_id,
            title=tr("{series}: {issue}", series=issue["series_name"], issue=issue["title"]),
            author="",
            has_audio=False,
            ebook_format="cbz",
            duration=0.0,
            library=issue["library"],
            comic=issue,
        )


def _shelf_ref(b: Book) -> tuple[str, str]:
    """Where a book goes in a collection: an Audiobookshelf item, or a Kavita series."""
    return ("kavita", str(b.comic["series_id"])) if b.comic else ("abs", b.id)


def build_index(abs_: AbsClient, account_id: int, limits: limits_.Limits | None) -> Index:
    index = Index()
    for item, lib in book_items(abs_, account_id):
        card = library.card(item, {})
        if limits is not None:
            card = limits.book(card, item)
        if card is not None:
            index.add(card, item, lib.get("name") or "")
    return index


# --- what would change ----------------------------------------------------------------


def _fits(kind: str, b: Book) -> bool:
    if kind == "audio":
        return b.has_audio
    if kind == "pdf":
        return b.ebook_format == "pdf"
    if kind == "comic":
        return b.ebook_format in COMIC_FORMATS
    return b.ebook_format in EBOOK_FORMATS


def _pick(kind: str, ids: list[str], index: Index) -> Book | None:
    return next((index.books[i] for i in ids if _fits(kind, index.books[i])), None)


def _main(e: dict, ids: list[str], index: Index) -> Book:
    """The version a finished mark and shelves go on: the one like their main file."""
    for kind in e["kinds"][:1] + ["ebook", "pdf", "audio", "comic"]:
        b = _pick(kind, ids, index)
        if b is not None:
            return b
    return index.books[ids[0]]


def _same_edition(how: str) -> bool:
    """Whether places inside the file (EPUB places, bookmarks) fit: the same
    file, or the same edition."""
    return how in ("isbn", "path")


def track_starts(tracks: list[dict]) -> list[float]:
    """Where each track starts in the whole book, in seconds, first track
    first (from the lengths when Audiobookshelf doesn't say, as playback
    does)."""
    if any(t.get("startOffset") is None for t in tracks):
        starts, at = [], 0.0
        for t in sorted(tracks, key=lambda t: int(t.get("index") or 0)):
            starts.append(at)
            at += float(t.get("duration") or 0)
        return starts
    return sorted(float(t["startOffset"]) for t in tracks)


def _audio_seconds(
    ms: int, track: int | None, b: Book, tracks: list[dict] | None, fraction: float | None = None
) -> tuple[float | None, bool]:
    """Where in the whole audiobook a place is (Audiobookshelf counts from the
    start of the book; BookLore from the start of one track), and whether
    it's only near: worked out from how far in (``fraction``, for places)
    when the tracks don't line up."""
    seconds: float | None = ms / 1000
    if track:
        starts = track_starts(tracks or [])
        seconds = starts[track] + ms / 1000 if track < len(starts) else None
    if seconds is not None and b.duration and seconds > b.duration:
        seconds = None
    if fraction and b.duration:  # 0 or missing: BookLore didn't say how far in
        near = fraction * b.duration
        if seconds is None or abs(seconds - near) > max(120.0, 0.02 * b.duration):
            return near, True
    return seconds, False


def plan(
    e: dict,
    ids: list[str],
    how: str,
    index: Index,
    progress: dict[str, dict],
    tracks: dict[str, list[dict]],
    have: dict,
) -> dict:
    """What bringing one book over would do, against what Bookend has now:
    the changes, what Bookend keeps (its own is newer), and what can't come
    (each a "what" and a "why")."""
    changes: list[dict] = []
    kept: list[str] = []
    left: list[dict] = []
    main = _main(e, ids, index)

    def newer(p: dict) -> bool:
        # Bookend's is newer than BookLore's (or BookLore didn't say when, and Bookend has one).
        at = int(p.get("lastUpdate") or 0)
        return at >= e["read_at"] > 0 or (
            not e["read_at"] and bool(p.get("progress") or p.get("ebookProgress"))
        )

    if e["status"] == "READ":
        ours = progress.get(main.id) or {}
        if ours.get("isFinished"):
            pass  # already the same
        elif newer(ours) and (ours.get("progress") or ours.get("ebookProgress")):
            kept.append(tr("You've read it in Bookend since, so it isn't marked finished"))
        else:
            changes.append({"what": "finished", "item_id": main.id, "at": e["finished_at"]})
    if e["status"] in STATUS_WORDS:
        left.append(
            _why(
                tr("The status \u201c{name}\u201d", name=tr(STATUS_WORDS[e["status"]])),
                tr("Bookend has no such status"),
            )
        )

    if e["status"] in STOPPED or (e["status"] == "READ" and e["places"]):
        if e["places"] and e["status"] in STOPPED:
            left.append(_why(tr("The place"), tr("You'd stopped reading it in BookLore")))
    else:
        for p in e["places"]:
            b = _pick(p["kind"], ids, index)
            if b is None:
                left.append(_no_version(p["kind"], "place"))
                continue
            theirs = progress.get(b.id) or {}
            change: dict[str, Any] = {
                "what": "place",
                "kind": p["kind"],
                "item_id": b.id,
                "fraction": p["fraction"],
            }
            if p["kind"] == "audio":
                seconds, near = _audio_seconds(p["ms"], p["track"], b, tracks.get(b.id), p["fraction"])
                if seconds is None:
                    left.append(
                        _why(tr("The audiobook place"), tr("Its tracks don't line up with Bookend's"))
                    )
                    continue
                change.update(seconds=round(seconds, 1), near=near, duration=b.duration)
                there = abs(float(theirs.get("currentTime") or 0) - change["seconds"]) < 1
            else:
                if p["kind"] != "ebook":
                    change["location"] = str(p["page"])
                elif p["cfi"] and _same_edition(how):
                    change["location"] = p["cfi"]
                else:
                    change["near"] = True  # how far in only: the book opens at the start
                there = abs(float(theirs.get("ebookProgress") or 0) - p["fraction"]) < 0.001 and change.get(
                    "location"
                ) in (None, theirs.get("ebookLocation"))
            if there:
                continue
            if theirs.get("isFinished"):
                kept.append(tr("It's finished in Bookend, so the place isn't moved"))
            elif newer(theirs):
                kept.append(tr("Bookend's place is newer, so it stays"))
            else:
                changes.append(change)

    source, ref = _shelf_ref(main)
    for name in e["shelves"]:
        if (source, ref) not in have["shelves"].get(collections.name_key(name), set()):
            changes.append({"what": "shelf", "name": name, "item_id": main.id, "source": source, "ref": ref})

    for m in e["bookmarks"]:
        b = _pick(m["kind"], ids, index)
        if b is None:
            left.append(_no_version(m["kind"], "bookmark"))
            continue
        if m["kind"] == "ebook" and not _same_edition(how):
            left.append(_why(tr("A bookmark"), tr("The book in Bookend may be another edition")))
            continue
        if b.comic:
            left.append(_why(tr(BOOKMARK_IN["comic"]), tr("Bookend doesn't keep bookmarks in comics")))
            continue
        mark: dict[str, Any] = {
            "what": "bookmark",
            "kind": m["kind"],
            "item_id": b.id,
            "title": m["title"],
            "note": m["note"],
        }
        if m["kind"] == "audio":
            seconds, _near = _audio_seconds(m["ms"], m["track"], b, tracks.get(b.id))
            if seconds is None:
                left.append(_why(tr("An audiobook bookmark"), tr("Its tracks don't line up with Bookend's")))
                continue
            if any(abs(t - seconds) < SAME_BOOKMARK_SECONDS for t in have["audio_marks"].get(b.id, [])):
                continue
            mark["seconds"] = round(seconds, 3)
        else:
            mark["location"] = m["cfi"] if m["kind"] == "ebook" else str(m["page"])
            mark["fraction"] = m.get("fraction") or 0.0
            if mark["location"] in have["ebook_marks"].get(b.id, set()):
                continue
        changes.append(mark)

    if e.get("marks_unread"):
        left.append(
            _why(
                tr("Its bookmarks"),
                tr(
                    "Bookend reads bookmarks from the {count} books read most recently",
                    count=f"{MAX_BOOKMARK_BOOKS:,}",
                ),
            )
        )
    if e["rating"]:
        left.append(
            _why(tr("Your rating ({rating})", rating=e["rating"]), tr("Bookend has no ratings of your own"))
        )
    left += [_why(o, tr("BookLore only had how far in")) for o in e["other"]]
    return {"changes": changes, "kept": kept, "left": left, "main": main.id}


def _why(what: str, why: str) -> dict:
    return {"what": what, "why": why}


# Why a place or bookmark can't come, by the kind of version Bookend lacks.
PLACE_IN = {
    "audio": keep("The place in the audiobook"),
    "pdf": keep("The place in the PDF"),
    "comic": keep("The place in the comic file"),
    "ebook": keep("The place in the ebook"),
}
BOOKMARK_IN = {
    "audio": keep("A bookmark in the audiobook"),
    "pdf": keep("A bookmark in the PDF"),
    "comic": keep("A bookmark in the comic file"),
    "ebook": keep("A bookmark in the ebook"),
}
NO_VERSION = {
    "audio": keep("There's no audiobook of it in Bookend"),
    "pdf": keep("There's no PDF of it in Bookend"),
    "comic": keep("There's no comic file of it in Bookend"),
    "ebook": keep("There's no ebook of it in Bookend"),
}


def _no_version(kind: str, what: str) -> dict:
    """Why a place or bookmark can't come: Bookend has no version of that kind."""
    kind = kind if kind in NO_VERSION else "ebook"
    thing = PLACE_IN if what == "place" else BOOKMARK_IN
    return _why(tr(thing[kind]), tr(NO_VERSION[kind]))


# --- the preview, kept a while ------------------------------------------------------------


@dataclass
class Waiting:
    account_id: int
    made: float
    entries: dict[str, dict]
    found: dict[str, tuple[list[str], str, bool]]
    # Books past MAX_BOOKS, which weren't read.
    too_many: int = 0
    # The Kavita issues the look found (booklore_comics), and whether Kavita didn't answer.
    comics: dict[str, dict] = field(default_factory=dict)
    comics_unreachable: bool = False
    token: str = field(default_factory=lambda: secrets.token_urlsafe(16))


_waiting: dict[int, Waiting] = {}
_looks: dict[int, list[float]] = {}
# The people whose move-over is being brought over now: one at a time each.
_bringing: set[int] = set()
_lock = threading.Lock()
TOO_OLD = keep("That look at BookLore is too old. Sign in to BookLore again to see it afresh.")
ALREADY = keep("Bookend is bringing this over already. Wait for it to finish, then open the page again.")


def forget_all() -> None:
    with _lock:
        _waiting.clear()
        _looks.clear()
        _bringing.clear()


def count_look(account_id: int, now: float | None = None) -> None:
    """One more try at signing in to BookLore through Bookend; too many in a
    while and Bookend says wait (so it can't be used to guess passwords)."""
    now = time.time() if now is None else now
    with _lock:
        recent = [t for t in _looks.get(account_id, []) if now - t < LOOK_WINDOW]
        if len(recent) >= MAX_LOOKS:
            raise Problem(tr("That's a lot of tries. Wait ten minutes, then try again."), 429)
        _looks[account_id] = [*recent, now]


def _valid(account_id: int, token: str) -> Waiting:
    # With _lock held.
    if account_id in _bringing:
        raise Problem(tr(ALREADY), 409)
    w = _waiting.get(account_id)
    if w is None or not secrets.compare_digest(w.token, token) or time.time() - w.made > WAIT_SECONDS:
        raise Problem(tr(TOO_OLD), 409)
    return w


def check(account_id: int, token: str) -> None:
    """Stop here unless the person's preview is still there and isn't being
    brought over already (before the backup is made)."""
    with _lock:
        _valid(account_id, token)


def _take(account_id: int, token: str) -> Waiting:
    """The preview, taken out so it's brought over once."""
    with _lock:
        w = _valid(account_id, token)
        del _waiting[account_id]
        _bringing.add(account_id)
        return w


def _finished(w: Waiting, *, put_back: bool) -> None:
    with _lock:
        _bringing.discard(w.account_id)
        if put_back:
            _waiting.setdefault(w.account_id, w)


def _have(db: Session, abs_: AbsClient, account_id: int) -> dict:
    """What the person already has in Bookend, so nothing comes twice."""
    shelves: dict[str, set[str]] = {}
    for c in db.scalars(select(PersonalCollection).where(PersonalCollection.account_id == account_id)):
        items = db.execute(
            select(PersonalCollectionItem.source, PersonalCollectionItem.item_id).where(
                PersonalCollectionItem.collection_id == c.id
            )
        )
        shelves.setdefault(collections.name_key(c.name), set()).update((src, i) for src, i in items)
    ebook_marks: dict[str, set[str]] = {}
    for item_id, location in db.execute(
        select(EbookBookmark.item_id, EbookBookmark.location).where(EbookBookmark.account_id == account_id)
    ):
        ebook_marks.setdefault(item_id, set()).add(location)
    audio_marks: dict[str, list[float]] = {}
    me = abs_.get("/api/me") or {}
    for b in me.get("bookmarks") or []:
        if b.get("libraryItemId"):
            audio_marks.setdefault(b["libraryItemId"], []).append(float(b.get("time") or 0))
    return {"shelves": shelves, "ebook_marks": ebook_marks, "audio_marks": audio_marks}


def _tracks(abs_: AbsClient, entries: list[tuple[dict, list[str]]], index: Index) -> dict[str, list[dict]]:
    """Each audiobook's tracks, for places in later tracks (BookLore counts
    from the start of a track). Only asked for the books that need it."""
    out: dict[str, list[dict]] = {}
    for e, ids in entries:
        if len(out) >= MAX_TRACK_LOOKS:
            break
        if not any(p.get("kind") == "audio" and p.get("track") for p in e["places"] + e["bookmarks"]):
            continue
        b = _pick("audio", ids, index)
        if b is None or b.id in out:
            continue
        try:
            item = abs_.get(f"/api/items/{b.id}", expanded=1) or {}
        except AbsError:
            continue
        out[b.id] = list((item.get("media") or {}).get("tracks") or [])
    return out


def _row(e: dict, ids: list[str], how: str, sure: bool, index: Index, made: dict | None) -> dict:
    return {
        "key": e["key"],
        "title": e["title"],
        "author": ", ".join(e["authors"]),
        "how": how,
        "sure": sure,
        "matches": [index.books[i].out() for i in ids],
        **(made or {"changes": [], "kept": [], "left": []}),
    }


def look(db: Session, abs_: AbsClient, account_id: int, raw: dict, kavita: Any = None) -> dict:
    """Read what BookLore sent, find each book, and keep it a while: the
    preview the person looks over before anything is saved."""
    marks = raw.get("bookmarks") or {}
    unread = set(raw.get("marks_unread") or [])
    entries = []
    for b in raw.get("books") or []:
        e = entry(b, marks.get(str(b.get("id")), []))
        if e["key"] in unread:
            e["marks_unread"] = True
        entries.append(e)
    nothing = sum(1 for e in entries if not has_something(e))
    entries = [e for e in entries if has_something(e)]
    limits = limits_.of(abs_)
    index = build_index(abs_, account_id, limits)
    found = {e["key"]: index.find(e) for e in entries}
    # Comics: found in Kavita, unless Audiobookshelf has the comic file itself.
    cindex = comics_.build(kavita, entries, limits) if kavita is not None else comics_.ComicIndex()
    _add_comics(index, cindex.issues, limits)
    for e in entries:
        if not comics_.wanted(e):
            continue
        ids, _how, sure = found[e["key"]]
        if sure and _pick("comic", ids, index) is not None:
            continue
        in_kavita = cindex.find(e)
        if in_kavita[0] and (in_kavita[2] or not sure):
            found[e["key"]] = in_kavita
    with _lock:
        _waiting[account_id] = w = Waiting(
            account_id,
            time.time(),
            {e["key"]: e for e in entries},
            found,
            too_many=int(raw.get("too_many") or 0),
            comics=cindex.issues,
            comics_unreachable=cindex.unreachable,
        )
    out = preview(db, abs_, account_id, w, index)
    out["nothing"] = nothing
    out["found"] = len(entries) + nothing
    return out


def preview(db: Session, abs_: AbsClient, account_id: int, w: Waiting, index: Index) -> dict:
    progress = library.progress_map(abs_)
    progress.update(comics_.progress(db, account_id, list(w.comics)))
    have = _have(db, abs_, account_id)
    sure = [(e, w.found[k][0]) for k, e in w.entries.items() if w.found[k][2]]
    tracks = _tracks(abs_, sure, index)
    rows, choose, missing, same = [], [], [], 0
    planned = []
    for key, e in w.entries.items():
        ids, how, is_sure = w.found[key]
        if not ids:
            missing.append(_row(e, [], how, False, index, None))
        elif not is_sure:
            choose.append(_row(e, ids, how, False, index, None))
        else:
            planned.append((e, ids, how, plan(e, ids, how, index, progress, tracks, have)))
    _one_each([(e, made) for e, _ids, _how, made in planned])
    for e, ids, how, made in planned:
        if not made["changes"] and not made["kept"]:
            same += 1  # nothing new (what can't come is still on the list afterwards)
            continue
        rows.append(_row(e, ids, how, True, index, made))
    by_title = lambda r: (r["title"].casefold(), r["key"])  # noqa: E731
    return {
        "token": w.token,
        "rows": sorted(rows, key=by_title),
        "choose": sorted(choose, key=by_title),
        "missing": sorted(missing, key=by_title),
        "same": same,
        "too_many": w.too_many,
        "comics_unreachable": w.comics_unreachable,
    }


def _one_each(planned: list[tuple[dict, dict]]) -> None:
    """When several BookLore books are the same Bookend book (copies in two
    libraries, say): its place and finished mark come from the one read most
    recently, and a shelf or bookmark comes once."""
    newest: dict[str, tuple[int, str]] = {}
    for e, made in planned:
        for c in made["changes"]:
            if c["what"] in ("place", "finished"):
                best = newest.get(c["item_id"])
                if best is None or e["read_at"] > best[0]:
                    newest[c["item_id"]] = (e["read_at"], e["key"])
    seen: set[tuple] = set()
    for e, made in planned:
        keep = []
        for c in made["changes"]:
            if c["what"] in ("place", "finished"):
                if newest[c["item_id"]][1] != e["key"]:
                    made["left"].append(
                        _why(_what(c), tr("Another copy of it in BookLore was read more recently"))
                    )
                    continue
            else:
                key = (
                    c["what"],
                    c.get("ref") or c["item_id"],
                    collections.name_key(c["name"]) if c["what"] == "shelf" else "",
                    c.get("location") or "",
                    round(c["seconds"]) if c.get("seconds") is not None else None,
                )
                if key in seen:
                    continue
                seen.add(key)
            keep.append(c)
        made["changes"] = keep


# --- bringing it over --------------------------------------------------------------------


def _progress_body(change: dict) -> dict:
    if change["what"] == "finished":
        body: dict[str, Any] = {"isFinished": True}
        if change.get("at"):
            body["finishedAt"] = change["at"]
        return body
    if change["kind"] == "audio":
        body = {"currentTime": change["seconds"]}
        if change.get("duration"):
            body["duration"] = change["duration"]
            body["progress"] = min(1.0, change["seconds"] / change["duration"])
        return body
    body = {"ebookProgress": round(change["fraction"], 4)}
    if change.get("location"):
        body["ebookLocation"] = change["location"]
    elif change["kind"] == "ebook":
        # Another edition: BookLore's place inside it doesn't fit, and Bookend's older one is
        # replaced, so the book opens at the start (as the preview says).
        body["ebookLocation"] = ""
    return body


def bring(
    db: Session,
    abs_: AbsClient,
    account_id: int,
    token: str,
    picked: dict[str, str | None],
    skip: set[str],
) -> ImportRun:
    """Save what the person chose: the sure matches they kept, and the books
    they picked for the unsure ones (``picked``: BookLore's id to Bookend's).
    The route makes the backup first. Everything changed is kept so Undo can
    put it back. One at a time per person: the preview is taken out first,
    and put back if this stops before anything is saved."""
    w = _take(account_id, token)
    try:
        run = _bring(db, abs_, account_id, w, picked, skip)
    except BaseException:
        _finished(w, put_back=True)
        raise
    _finished(w, put_back=False)
    return run


SIGN_IN_ENDED = keep(
    "Bookend's sign-in to Audiobookshelf ran out partway. Look at BookLore again to bring the rest"
)


def _bring(
    db: Session,
    abs_: AbsClient,
    account_id: int,
    w: Waiting,
    picked: dict[str, str | None],
    skip: set[str],
) -> ImportRun:
    limits = limits_.of(abs_)
    index = build_index(abs_, account_id, limits)
    _add_comics(index, w.comics, limits)
    progress = library.progress_map(abs_)
    progress.update(comics_.progress(db, account_id, list(w.comics)))
    have = _have(db, abs_, account_id)
    chosen: list[tuple[dict, list[str], str]] = []
    left: list[dict] = []
    for key, e in w.entries.items():
        ids, how, sure = w.found[key]
        if key in skip:
            left.append(_left(e, _why(tr("Everything"), tr("You left it out"))))
            continue
        if not sure:
            pick = picked.get(key)
            if not (pick and pick in ids and pick in index.books):
                why = tr("You didn't pick which book it is") if ids else tr("Not found in your library")
                left.append(_left(e, _why(tr("Everything"), why)))
                continue
            ids, how = [pick], "picked"
        ids = [i for i in ids if i in index.books]
        if not ids:
            left.append(_left(e, _why(tr("Everything"), tr("Not found in your library"))))
            continue
        chosen.append((e, ids, how))
    tracks = _tracks(abs_, [(e, ids) for e, ids, _ in chosen], index)
    planned = [(e, plan(e, ids, how, index, progress, tracks, have)) for e, ids, how in chosen]
    _one_each(planned)
    if w.too_many:
        left.append(
            {
                "title": tr_n(w.too_many, "{n} more book", "{n} more books"),
                "author": "",
                "what": tr("Everything"),
                "why": tr("Bookend reads up to {count} books from BookLore", count=f"{MAX_BOOKS:,}"),
            }
        )

    undo: dict[str, list] = {
        "progress": [],
        "collections": [],
        "items": [],
        "ebook_marks": [],
        "audio_marks": [],
        "comics": [],
    }
    counts = {"books": 0, "finished": 0, "places": 0, "shelves": 0, "bookmarks": 0, "left": 0}
    before: dict[str, dict] = {}
    written: dict[str, int] = {}
    # Bookend's own rows (collections, ebook bookmarks), saved together at the end so the
    # database isn't held while Audiobookshelf is asked.
    later: list[tuple[dict, dict]] = []
    done: set[str] = set()
    now = _now_ms()
    for n, (e, made) in enumerate(planned):
        left += [_left(e, why) for why in made["left"]]
        ended = False
        for change in made["changes"]:
            if (
                change["what"] == "shelf"
                or (change["what"] == "bookmark" and change["kind"] != "audio")
                or comics_.is_comic(change["item_id"])
            ):
                later.append((e, change))
                continue
            try:
                _apply_abs(abs_, change, progress, before, written, undo)
            except AbsAuthError:
                ended = True
                break
            except AbsError as problem:
                left.append(
                    _left(e, _why(_what(change), tr("Bookend couldn't save it ({problem})", problem=problem)))
                )
                continue
            counts[COUNTS[change["what"]]] += 1
            done.add(e["key"])
        if ended:
            # Keep what's done (so it can be undone); the rest waits for another look.
            left.append(_left(e, _why(tr("The rest of it"), tr(SIGN_IN_ENDED))))
            left += [
                _left(rest, _why(tr("Everything"), tr(SIGN_IN_ENDED))) for rest, _made in planned[n + 1 :]
            ]
            break
    shelves: dict[str, int] = {}
    for e, change in later:
        try:
            if change["what"] == "shelf":
                source, ref = change.get("source") or "abs", change.get("ref") or change["item_id"]
                _add_to_shelf(db, account_id, change["name"], source, ref, shelves, undo, now)
            elif comics_.is_comic(change["item_id"]):
                comics_.apply(db, account_id, change, index.books[change["item_id"]].comic, undo, now // 1000)
            else:
                _add_ebook_mark(db, account_id, change, undo, now)
        except collections.CollectionProblem as problem:
            left.append(
                _left(e, _why(_what(change), tr("Bookend couldn't save it ({problem})", problem=problem)))
            )
            continue
        counts[COUNTS[change["what"]]] += 1
        done.add(e["key"])
    undo["progress"] = [[item_id, old, written.get(item_id, now)] for item_id, old in before.items()]
    counts["books"] = len(done)
    counts["left"] = len(left)
    run = ImportRun(
        account_id=account_id,
        source=SOURCE,
        created_at=now,
        summary=json.dumps(counts),
        left=json.dumps(left),
        undo=json.dumps(undo),
    )
    db.add(run)
    db.commit()
    collections.forget()
    log.info("Move-over from BookLore for account %s: %s", account_id, counts)
    return run


COUNTS = {"finished": "finished", "place": "places", "shelf": "shelves", "bookmark": "bookmarks"}
BEFORE_KEYS = ("currentTime", "duration", "progress", "ebookLocation", "ebookProgress", "isFinished")


def _apply_abs(
    abs_: AbsClient,
    change: dict,
    progress: dict[str, dict],
    before: dict[str, dict],
    written: dict[str, int],
    undo: dict,
) -> None:
    """Make one change in Audiobookshelf, noting what Undo needs: what the
    progress was before, and when Bookend wrote it."""
    item_id = change["item_id"]
    if change["what"] in ("finished", "place"):
        old = progress.get(item_id)
        abs_.patch(f"/api/me/progress/{item_id}", _progress_body(change))
        before.setdefault(
            item_id, {"existed": old is not None, **{k: (old or {}).get(k) for k in BEFORE_KEYS}}
        )
        written[item_id] = _now_ms()
    else:
        title = change["title"] or change["note"][:300] or "Bookmark"
        abs_.post(f"/api/me/item/{item_id}/bookmark", {"time": change["seconds"], "title": title})
        undo["audio_marks"].append([item_id, change["seconds"]])


def _add_ebook_mark(db: Session, account_id: int, change: dict, undo: dict, now: int) -> None:
    mark = EbookBookmark(
        account_id=account_id,
        item_id=change["item_id"],
        location=change["location"],
        fraction=float(change.get("fraction") or 0.0),
        label=change["title"],
        note=change["note"],
        created_at=now,
        updated_at=now,
    )
    db.add(mark)
    db.flush()
    undo["ebook_marks"].append(mark.id)


def _what(change: dict) -> str:
    if change["what"] == "shelf":
        return tr("The shelf \u201c{name}\u201d", name=change["name"])
    if change["what"] == "finished":
        return tr("Finished")
    if change["what"] == "place":
        return tr("The place")
    return tr("A bookmark")


def _left(e: dict, why: dict) -> dict:
    return {"title": e["title"], "author": ", ".join(e["authors"]), **why}


def _add_to_shelf(
    db: Session,
    account_id: int,
    name: str,
    source: str,
    item_id: str,
    shelves: dict[str, int],
    undo: dict,
    now: int,
) -> None:
    """Put a book (or a Kavita comic series) in the person's own collection
    with the shelf's name, making the collection if they have none by that
    name."""
    key = collections.name_key(name)
    cid = shelves.get(key)
    if cid is None:
        mine = db.scalars(select(PersonalCollection).where(PersonalCollection.account_id == account_id)).all()
        row = next((c for c in mine if collections.name_key(c.name) == key), None)
        if row is None:
            if len(mine) >= collections.MAX_PERSONAL:
                raise collections.CollectionProblem(
                    tr("you have {count} collections, the most there can be", count=collections.MAX_PERSONAL),
                    429,
                )
            row = PersonalCollection(
                account_id=account_id,
                name=name,
                description=tr(MADE_NOTE),
                created_at=now // 1000,
                updated_at=now // 1000,
            )
            db.add(row)
            db.flush()
            undo["collections"].append(row.id)
        cid = shelves[key] = row.id
    if db.get(PersonalCollectionItem, (cid, source, item_id)) is not None:
        return
    where = PersonalCollectionItem.collection_id == cid
    if (
        db.scalar(select(func.count()).select_from(PersonalCollectionItem).where(where)) or 0
    ) >= collections.MAX_ITEMS:
        raise collections.CollectionProblem(
            tr("a collection can have {count} books at most", count=collections.MAX_ITEMS), 429
        )
    last = db.scalar(select(func.max(PersonalCollectionItem.position)).where(where))
    db.add(
        PersonalCollectionItem(
            collection_id=cid, source=source, item_id=item_id, position=(last or 0) + 1, added_at=now // 1000
        )
    )
    db.flush()
    if cid not in undo["collections"]:
        undo["items"].append([cid, item_id, source])


# --- afterwards ---------------------------------------------------------------------------


def run_out(run: ImportRun) -> dict:
    return {
        "id": run.id,
        "source": run.source,
        "created_at": run.created_at,
        "undone_at": run.undone_at or None,
        "summary": json.loads(run.summary or "{}"),
        "left": json.loads(run.left or "[]"),
    }


def last_run(db: Session, account_id: int) -> ImportRun | None:
    return db.scalar(
        select(ImportRun)
        .where(ImportRun.account_id == account_id, ImportRun.source == SOURCE)
        .order_by(ImportRun.id.desc())
        .limit(1)
    )


def left_csv(run: ImportRun) -> str:
    """What didn't come across, as a CSV file."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([tr("Title"), tr("Author"), tr("What"), tr("Why")])
    for row in json.loads(run.left or "[]"):
        w.writerow([_safe(row.get(k, "")) for k in ("title", "author", "what", "why")])
    return out.getvalue()


def _safe(text: Any) -> str:
    # A cell starting like a formula would run as one in a spreadsheet.
    text = "" if text is None else str(text)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _old_body(old: dict) -> dict:
    """The progress as it was before the move-over."""
    body: dict[str, Any] = {
        "currentTime": float(old.get("currentTime") or 0),
        "progress": float(old.get("progress") or 0),
        "ebookProgress": float(old.get("ebookProgress") or 0),
        "ebookLocation": old.get("ebookLocation") or "",
        "isFinished": bool(old.get("isFinished")),
    }
    if old.get("duration"):
        body["duration"] = float(old["duration"])
    return body


def undo(db: Session, abs_: AbsClient, account_id: int, run_id: int) -> dict:
    """Put back what the move-over replaced. A book read in Bookend since
    keeps its newer place."""
    run = db.get(ImportRun, run_id)
    if run is None or run.account_id != account_id:
        raise Problem(tr("That move-over isn't there any more."), 404)
    if run.undone_at:
        raise Problem(tr("That move-over was already undone."), 409)
    steps = json.loads(run.undo or "{}")
    progress = library.progress_map(abs_)
    kept = 0
    # What Audiobookshelf didn't take: kept on the run, for Undo again.
    failed: dict[str, list] = {"progress": [], "audio_marks": []}
    for step in steps.get("progress") or []:
        item_id, old, written_at = step
        now_p = progress.get(item_id) or {}
        if int(now_p.get("lastUpdate") or 0) > int(written_at) + 60_000:
            kept += 1  # read in Bookend since: the newer place stays
            continue
        try:
            if old.get("existed"):
                abs_.patch(f"/api/me/progress/{item_id}", _old_body(old))
            elif now_p.get("id"):
                abs_.delete(f"/api/me/progress/{now_p['id']}")
            else:
                abs_.patch(
                    f"/api/me/progress/{item_id}",
                    {"currentTime": 0, "progress": 0, "ebookProgress": 0, "isFinished": False},
                )
        except AbsError:
            failed["progress"].append(step)
    for step in steps.get("audio_marks") or []:
        try:
            bookmarks_.remove_audio(abs_, step[0], step[1])
        except AbsError:
            failed["audio_marks"].append(step)
    for mark_id in steps.get("ebook_marks") or []:
        mark = db.get(EbookBookmark, mark_id)
        if mark is not None and mark.account_id == account_id:
            db.delete(mark)
    kept += comics_.put_back(db, account_id, steps.get("comics") or [])
    for cid, item_id, *source in steps.get("items") or []:
        # Runs from before comics came over name no source: they're all Audiobookshelf's.
        found = db.get(PersonalCollectionItem, (cid, source[0] if source else "abs", item_id))
        if found is not None:
            db.delete(found)
    for cid in steps.get("collections") or []:
        row = db.get(PersonalCollection, cid)
        if row is not None and row.account_id == account_id:
            db.query(PersonalCollectionItem).filter(PersonalCollectionItem.collection_id == cid).delete()
            db.delete(row)
    missed = len(failed["progress"]) + len(failed["audio_marks"])
    if missed:
        # Bookend's own part is done; only what Audiobookshelf didn't take is tried again.
        run.undo = json.dumps(failed)
    else:
        run.undone_at = _now_ms()
    db.commit()
    collections.forget()
    log.info(
        "Move-over %s undone for account %s (%s kept, %s to try again)", run.id, account_id, kept, missed
    )
    return {"undone": not missed, "kept": kept, "failed": missed}
