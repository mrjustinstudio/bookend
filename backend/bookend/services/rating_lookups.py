"""Asking outside sources about titles' age ratings, in the background
(services/ratings.py keeps and weighs what they say).

- Kavita: the age rating of every comic series, read a few dozen requests
  at a time (one per rating Kavita has, per library).
- Open Library: a book's subjects. Free, no key; asked by ISBN, or else by
  title only (the author is compared here, never sent), at most one book a
  second.
- Google Books: a book's maturity rating, only once an admin saves a Google
  Books key on the Connections page (Google turns away requests with no key).

A book is asked about once, then again after a month (or an hour, when a
source didn't answer). Titles and ISBNs are all that leave the server.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import TitleRating
from ..words import tr
from . import connections, descriptions, everything, ratings
from .abs import AbsClient
from .kavita import COMIC_TYPES, KavitaClient, KavitaError

log = logging.getLogger(__name__)

OPEN_LIBRARY = descriptions.OPEN_LIBRARY
GOOGLE_BOOKS = "https://www.googleapis.com"
USER_AGENT = descriptions.USER_AGENT
# Tests put stand-ins here.
transport: httpx.BaseTransport | None = None
google_transport: httpx.BaseTransport | None = None

ASK_AGAIN_AFTER = 30 * 24 * 3600
ASK_AGAIN_FAILED_AFTER = 3600
PER_RUN = 120  # books asked about in one run (the hourly chore, or Look up now)
PAUSE = 1.0  # between books, to be kind to Open Library
REQUEST_TIMEOUT = 8.0
MAX_SUBJECTS = 60
KAVITA_PAGE = 200
KAVITA_PAGES = 25

_running = threading.Lock()
_state: dict[str, Any] = {"running": False, "last_run": 0, "last_counts": {}}


def state() -> dict:
    return dict(_state)


# --- Kavita ----------------------------------------------------------------------


def read_kavita(db: Session, kavita: KavitaClient) -> int:
    """Every comic series' age rating, kept; how many series have one."""
    found: dict[str, tuple[int, str]] = {}
    for lib in kavita.libraries():
        if lib.get("type") not in COMIC_TYPES:
            continue
        for rating in ratings.KAVITA_RATED:
            for page in range(1, KAVITA_PAGES + 1):
                items, paging = kavita.series_page(
                    lib["id"], sort="name", page=page, size=KAVITA_PAGE, age_rating=rating
                )
                for s in items:
                    sid = s.get("id", s.get("seriesId"))
                    if sid is not None:
                        found[str(sid)] = (rating, s.get("localizedName") or s.get("name") or "")
                if not items or page >= int(paging.get("totalPages") or 1):
                    break
    kept = {r.ref: r for r in db.scalars(select(TitleRating).where(TitleRating.kind == "comic"))}
    for ref, row in kept.items():
        if ref not in found and "kavita" in ratings.stored_sources(row):
            ratings.keep_sources(db, "comic", ref, row.title, kavita=None)
    for ref, (rating, title) in found.items():
        if ratings.stored_sources(kept.get(ref)).get("kavita") != rating:
            ratings.keep_sources(db, "comic", ref, title, kavita=rating)
    db.commit()
    ratings.changed()
    return len(found)


# --- Open Library and Google Books ------------------------------------------------


def _book(item: dict) -> dict:
    metadata = (item.get("media") or {}).get("metadata") or {}
    authors = metadata.get("authorName") or ", ".join(
        a.get("name", "") for a in metadata.get("authors") or [] if isinstance(a, dict)
    )
    return {
        "title": metadata.get("title") or "",
        "subtitle": metadata.get("subtitle"),
        "isbn": metadata.get("isbn"),
        "authors": [{"name": n.strip()} for n in str(authors or "").split(",") if n.strip()],
    }


def open_library_subjects(client: httpx.Client, book: dict) -> list[str] | None:
    """The subjects of the Open Library work that is this book, or None
    when none fits. Raises httpx errors when Open Library doesn't answer."""
    authors = descriptions.people(book)
    tries: list[dict] = []
    isbn = descriptions._isbn(book)
    if isbn:
        tries.append({"isbn": isbn})
    title = (book.get("title") or "").strip()
    for words in (descriptions._short_title(title), title):
        if words and {"title": words} not in tries:
            tries.append({"title": words})
    for params in tries:
        r = client.get(
            "/search.json",
            params={**params, "fields": "key,title,subtitle,author_name,subject", "limit": 10},
        )
        r.raise_for_status()
        for doc in r.json().get("docs") or []:
            found = {
                "title": doc.get("title"),
                "subtitle": doc.get("subtitle"),
                "author": ", ".join(n for n in doc.get("author_name") or [] if isinstance(n, str)),
            }
            if descriptions._fits(book, authors, found):
                return [s for s in doc.get("subject") or [] if isinstance(s, str)][:MAX_SUBJECTS]
    return None


def _why(e: Exception) -> str:
    """What went wrong, without the address (Google's carries the key)."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"it answered {e.response.status_code}"
    return type(e).__name__


def google_maturity(client: httpx.Client, book: dict, key: str) -> str | None:
    """Google Books' maturity rating for this book ("MATURE" or
    "NOT_MATURE"), or None when no volume fits."""
    authors = descriptions.people(book)
    isbn = descriptions._isbn(book)
    title = descriptions._short_title((book.get("title") or "").strip())
    queries = [f"isbn:{isbn}"] if isbn else []
    if title:
        queries.append(f'intitle:"{title}"')
    for q in queries:
        r = client.get("/books/v1/volumes", params={"q": q, "maxResults": 10, "key": key})
        r.raise_for_status()
        for volume in r.json().get("items") or []:
            info = volume.get("volumeInfo") or {}
            found = {
                "title": info.get("title"),
                "subtitle": info.get("subtitle"),
                "author": ", ".join(a for a in info.get("authors") or [] if isinstance(a, str)),
            }
            if q.startswith("isbn:") or descriptions._fits(book, authors, found):
                value = str(info.get("maturityRating") or "")
                return value if value in ("MATURE", "NOT_MATURE") else None
    return None


def check_google_key(key: str, transport_: Any = None) -> str:
    """Plain words on whether a Google Books key works, or KeyProblem."""
    try:
        with httpx.Client(
            base_url=GOOGLE_BOOKS, timeout=REQUEST_TIMEOUT, transport=transport_ or google_transport
        ) as client:
            r = client.get(
                "/books/v1/volumes", params={"q": "isbn:9780316769488", "maxResults": 1, "key": key}
            )
    except httpx.HTTPError:
        raise connections.KeyProblem(tr("Google Books didn't answer. Try again in a minute.")) from None
    if r.status_code in (400, 401, 403):
        raise connections.KeyProblem(
            tr(
                "Google Books turned this key down. Check it was copied whole, and that the Books API is on for it."
            )
        )
    if r.status_code == 429:
        raise connections.KeyProblem(tr("Google Books says this key has used up today's lookups."))
    if r.status_code != 200:
        raise connections.KeyProblem(tr("Google Books answered {status}.", status=r.status_code))
    return tr("Works. Books are looked up on Google Books for their maturity rating.")


def due(row: TitleRating | None, now: int) -> bool:
    if row is None or not row.looked_at:
        return True
    wait = ASK_AGAIN_FAILED_AFTER if row.look_failed else ASK_AGAIN_AFTER
    return now - row.looked_at >= wait


def look_up_books(
    db: Session,
    abs_: AbsClient,
    *,
    limit: int = PER_RUN,
    pause: float = PAUSE,
    google_key: str | None = None,
) -> dict:
    """Ask Open Library (and Google Books, with a key) about books not
    asked about lately, oldest first; what happened."""
    now = int(time.time())
    kept = {r.ref: r for r in db.scalars(select(TitleRating).where(TitleRating.kind == "book"))}
    todo = [
        item
        for item, _ in everything.book_items(abs_, "ratings")
        if due(kept.get(item["id"]), now) and (_book(item)["title"])
    ]
    todo.sort(key=lambda i: kept[i["id"]].looked_at if i["id"] in kept else 0)
    counts = {"asked": 0, "found": 0, "failed": 0, "waiting": max(0, len(todo) - limit)}
    with (
        httpx.Client(
            base_url=OPEN_LIBRARY,
            timeout=REQUEST_TIMEOUT,
            transport=transport,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ) as ol,
        httpx.Client(base_url=GOOGLE_BOOKS, timeout=REQUEST_TIMEOUT, transport=google_transport) as google,
    ):
        for n, item in enumerate(todo[:limit]):
            if n and pause:
                time.sleep(pause)
            book = _book(item)
            found: dict[str, Any] = {}
            failed = False
            try:
                subjects = open_library_subjects(ol, book)
                found["openlibrary"] = subjects if subjects is not None else []
            except (httpx.HTTPError, ValueError) as e:
                log.info("Ratings: Open Library didn't answer for %s: %s", book["title"], e)
                failed = True
            if google_key:
                try:
                    found["google"] = google_maturity(google, book, google_key) or ""
                except (httpx.HTTPError, ValueError) as e:
                    # Never the error itself: its address carries the key.
                    log.info("Ratings: Google Books didn't answer for %s: %s", book["title"], _why(e))
                    failed = True
            row = ratings.keep_sources(db, "book", item["id"], book["title"], **found)
            row.looked_at, row.look_failed = int(time.time()), failed
            db.commit()
            counts["asked"] += 1
            counts["failed"] += int(failed)
            counts["found"] += int(bool(found.get("openlibrary")) or bool(found.get("google")))
    if counts["asked"]:
        ratings.changed()
    return counts


# --- one run -------------------------------------------------------------------


def run(
    db: Session,
    *,
    abs_transport: Any = None,
    kavita_transport: Any = None,
    limit: int = PER_RUN,
    pause: float = PAUSE,
) -> dict:
    """Read Kavita's ratings and ask about books due a look. Runs one at a
    time; a second call while one runs does nothing."""
    from ..config import settings
    from .users import admin_client  # here: users imports limits, which imports ratings

    if not _running.acquire(blocking=False):
        return {"busy": True}
    _state["running"] = True
    counts: dict[str, Any] = {}
    try:
        try:
            key = connections.key_for(db, connections.KAVITA)
            with KavitaClient(settings.kavita_url, key, transport=kavita_transport) as kavita:
                counts["comics_rated"] = read_kavita(db, kavita)
        except connections.NotConnected:
            pass
        except KavitaError as e:
            log.warning("Ratings: Kavita didn't answer: %s", e)
            counts["kavita_failed"] = True
        try:
            google_key = connections.key_for(db, connections.GOOGLE_BOOKS)
        except connections.NotConnected:
            google_key = None
        try:
            with admin_client(db, abs_transport) as abs_:
                counts.update(look_up_books(db, abs_, limit=limit, pause=pause, google_key=google_key))
        except connections.NotConnected:
            counts["no_admin_key"] = True
        _state["last_counts"] = counts
        _state["last_run"] = int(time.time())
        return counts
    finally:
        _state["running"] = False
        _running.release()


def start_in_background(**kwargs: Any) -> bool:
    """Look up now, without waiting (the Ratings page's button); False when
    a run is already going."""
    if _running.locked():
        return False

    def go() -> None:
        from ..db import SessionLocal

        with SessionLocal() as db:
            try:
                run(db, **kwargs)
            except Exception:  # noqa: BLE001 - a failed lookup must never stop Bookend
                log.exception("Ratings: looking up went wrong")

    threading.Thread(target=go, name="rating-lookups", daemon=True).start()
    return True
