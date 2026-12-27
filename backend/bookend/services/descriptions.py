"""A real description for books whose own is missing, or is only a note
about the file ("Uploaded by ...") rather than about the book.

The book is looked up on Open Library (free, no key: the server asks it
directly, sending only the title or ISBN), and when Open Library has nothing,
on Audible through Audiobookshelf's own book search (title only). Google
Books isn't used: without a key it turns most requests away ("quota
exceeded"). What's found is kept in Bookend's database and shown on the book
page; Audiobookshelf isn't changed, so a description added there later wins."""

from __future__ import annotations

import html
import logging
import re
import time
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..models import BookDescription
from . import matching
from .abs import AbsClient, AbsError

log = logging.getLogger(__name__)

OPEN_LIBRARY = "https://openlibrary.org"
USER_AGENT = "Bookend (self-hosted audiobook and ebook reader)"
# Tests put a stand-in Open Library here.
transport: httpx.BaseTransport | None = None
# Changes when the way books are looked up changes: answers found the old
# way (Google Books) are looked up again.
METHOD = "ol-audible-1"
# A book nothing was found for is asked about again after a week; one whose
# lookup failed (a source didn't answer) after an hour.
RETRY_AFTER = 7 * 24 * 3600
RETRY_FAILED_AFTER = 3600
# Each request may take this long, and no new one starts after BUDGET, so a
# book page never waits long the first time.
REQUEST_TIMEOUT = 5.0
BUDGET = 8.0
WORKS_TO_READ = 3
# How alike the titles and the authors must be for a found book to be this one.
TITLE_ENOUGH = 0.85
AUTHOR_ENOUGH = 0.7
NOTE = re.compile(
    r"^(uploaded|converted|scanned|ripped|proofed|proofread|created|prepared|formatted|"
    r"edited|made|shared|digiti[sz]ed|produced|encoded|compiled)\s+(by|with|using|in|for)\b",
    re.IGNORECASE,
)
WORK_KEY = re.compile(r"^/works/OL\d+W$")


class LookupFailed(Exception):
    """A source didn't answer: try again later, not in a week."""


def plain_words(description: Any) -> str:
    """A description as plain words on one line (no tags, no entities)."""
    if not isinstance(description, str):
        return ""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", description)).split())


def is_file_note(description: Any) -> bool:
    """A line about the file ("Uploaded by ...", "Converted with ...")
    rather than about the book."""
    return bool(NOTE.match(plain_words(description)))


def wanted(description: Any) -> bool:
    """Whether the book needs a description from elsewhere."""
    return not plain_words(description) or is_file_note(description)


def _flipped(name: str) -> str:
    """'Marrs, Jim' as 'Jim Marrs' (a one-word family name, then a comma)."""
    family, _, given = (part.strip() for part in name.partition(","))
    if given and family and " " not in family and "," not in given:
        return f"{given} {family}"
    return name.strip()


def people(book: dict) -> list[str]:
    """Each author's name, one per person: a single name like
    'Marrs, Jim; Dolan, Richard M.' (as some ebook files have it) is split."""
    names = [a.get("name") for a in book.get("authors") or [] if isinstance(a, dict)]
    out: list[str] = []
    for name in names or [book.get("author")]:
        if isinstance(name, str):
            out += [_flipped(p) for p in re.split(r"\s*(?:;|&|\band\b)\s*", name) if p.strip()]
    return out


def _short_title(title: str) -> str:
    """The title without what follows a colon or an opening bracket."""
    return re.split(r"\s*[:(\[]\s*", title, maxsplit=1)[0].strip()


def _fits(book: dict, authors: list[str], result: dict) -> bool:
    their_title = str(result.get("title") or "")
    if not their_title:
        return False
    title = book.get("title") or ""
    alike = max(
        matching.title_similarity(t, book.get("subtitle"), their_title, result.get("subtitle"), authors)
        for t in {title, _short_title(title)}
        if t
    )
    if alike < TITLE_ENOUGH:
        return False
    if authors and result.get("author"):
        return matching.people_similarity(authors, result["author"]) >= AUTHOR_ENOUGH
    # With no author to compare, the title alone has to be all but the same.
    return alike >= 0.95


def open_library_text(value: Any) -> str | None:
    """Open Library's description (a string, or {"type": ..., "value": ...})
    without its trailing list of links and with [words](links) as words."""
    text = value.get("value") if isinstance(value, dict) else value
    if not isinstance(text, str):
        return None
    text = re.split(r"\n\s*-{5,}\s*(?:\n|$)", text.replace("\r\n", "\n"))[0]
    text = re.sub(r"\[([^\]]+)\]\((?:[^)]*)\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\[\d+\]", r"\1", text)
    return text.strip() or None


def _isbn(book: dict) -> str:
    digits = re.sub(r"[^0-9Xx]", "", str(book.get("isbn") or ""))
    return digits if len(digits) in (10, 13) else ""


def from_open_library(book: dict, authors: list[str], deadline: float) -> str | None:
    """Open Library's description of the book, or None. Raises httpx errors
    when Open Library doesn't answer."""
    title = (book.get("title") or "").strip()
    tries: list[dict] = []
    if _isbn(book):
        tries.append({"isbn": _isbn(book)})
    for words in (_short_title(title), title):
        if words and {"title": words} not in tries:
            tries.append({"title": words})
    read: set[str] = set()
    with httpx.Client(
        base_url=OPEN_LIBRARY,
        timeout=REQUEST_TIMEOUT,
        transport=transport,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        for params in tries:
            if time.monotonic() > deadline:
                break
            r = client.get(
                "/search.json", params={**params, "fields": "key,title,subtitle,author_name", "limit": 10}
            )
            r.raise_for_status()
            for doc in r.json().get("docs") or []:
                key = str(doc.get("key") or "")
                found = {
                    "title": doc.get("title"),
                    "subtitle": doc.get("subtitle"),
                    "author": ", ".join(n for n in doc.get("author_name") or [] if isinstance(n, str)),
                }
                if not WORK_KEY.match(key) or key in read or not _fits(book, authors, found):
                    continue
                if len(read) >= WORKS_TO_READ or time.monotonic() > deadline:
                    return None
                read.add(key)
                work = client.get(f"{key}.json")
                work.raise_for_status()
                text = open_library_text(work.json().get("description"))
                if text and not wanted(text):
                    return text
    return None


def from_audible(abs_: AbsClient, book: dict, authors: list[str], deadline: float) -> str | None:
    """Audible's description of the book, through Audiobookshelf's search by
    title alone (a wrong author makes Audiobookshelf try slow guesses), or
    None. Raises AbsError when the search couldn't be made."""
    left = deadline - time.monotonic()
    words = _short_title((book.get("title") or "").strip())
    if left < 2 or not words:
        return None
    found = abs_.slow(
        "GET",
        "/api/search/books",
        timeout=min(REQUEST_TIMEOUT, left),
        provider="audible",
        title=words[:300],
        author="",
        id=book["id"],
    )
    for result in found if isinstance(found, list) else []:
        if (
            isinstance(result, dict)
            and not wanted(result.get("description"))
            and _fits(book, authors, result)
        ):
            return str(result["description"]).strip()
    return None


def look_up(abs_: AbsClient, book: dict) -> tuple[str | None, str]:
    """(description, where it's from), or (None, "") when neither source has
    the book. Raises LookupFailed when a source didn't answer and the other
    had nothing."""
    authors = people(book)
    deadline = time.monotonic() + BUDGET
    failed = False
    try:
        text = from_open_library(book, authors, deadline)
    except (httpx.HTTPError, ValueError) as e:
        log.info("Open Library didn't answer about %s: %s", book["id"], e)
        failed, text = True, None
    if text:
        return text, "Open Library"
    try:
        text = from_audible(abs_, book, authors, deadline)
    except AbsError as e:
        log.info("Audible's search didn't answer about %s: %s", book["id"], e)
        failed, text = True, None
    if text:
        return text, "Audible"
    if failed:
        raise LookupFailed
    return None, ""


def fill(abs_: AbsClient, db: Session, book: dict) -> dict:
    """``book`` (library.book's answer) with a real description when its own
    is missing or a file note: from what was found before, or looked up now
    and kept. A file note with nothing found in its place isn't shown."""
    if not wanted(book.get("description")):
        return book
    if is_file_note(book.get("description")):
        book["description"] = None
    title = (book.get("title") or "")[:500]
    row = db.get(BookDescription, book["id"])
    now = int(time.time())
    if row is None or row.method != METHOD or row.asked_title != title:
        stale = True
    elif row.text:
        stale = False
    else:
        stale = now - row.checked_at > (RETRY_FAILED_AFTER if row.source == "failed" else RETRY_AFTER)
    if stale:
        try:
            text, source = look_up(abs_, book)
        except LookupFailed:
            text, source = None, "failed"
        row = db.merge(
            BookDescription(
                item_id=book["id"], asked_title=title, text=text, source=source, method=METHOD, checked_at=now
            )
        )
        db.commit()
    if row.text:
        book["description"] = row.text
        book["description_source"] = row.source
    return book
