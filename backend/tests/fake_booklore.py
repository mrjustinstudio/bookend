"""A stand-in BookLore (or Grimmory) for the move-over tests: one person's
books, with their status, places and shelves, and their bookmarks, answered
the way Grimmory 3.7's API does (made-up books and people only).

It records every call, so tests can check Bookend only ever reads."""

from __future__ import annotations

import json

import httpx

ADDRESS = "http://booklore.test:6060"
USER, PASSWORD = "robin", "booklore password 1"
TOKEN = "made-up-booklore-token"

# Each made-up book's BookLore id.
HAIL_MARY, RAMA, ARMADA, RAMA_TWO, MISSING, UNSURE, UNREAD = 101, 102, 103, 104, 105, 106, 107

HAIL_MARY_ISBN = "9781234567897"  # made up for these tests
RAMA_TWO_ISBN10 = "0553287893"
ARMADA_ASIN = "B00MADEUP1"


def _file(kind: str, path: str) -> dict:
    name = path.rsplit("/", 1)[-1]
    return {"id": len(path), "fileName": name, "filePath": path, "bookType": kind, "folderBased": False}


def _book(book_id: int, title: str, authors: list[str], files: list[dict], **extra) -> dict:
    meta = extra.pop("metadata", {})
    return {
        "id": book_id,
        "libraryId": 1,
        "title": title,
        "metadata": {"title": title, "authors": authors, **meta},
        "primaryFile": files[0] if files else None,
        "alternativeFormats": files[1:],
        "shelves": [],
        **extra,
    }


def books() -> list[dict]:
    return [
        _book(
            HAIL_MARY,
            "Project Hail Mary",
            ["Andy Weir"],
            [_file("AUDIOBOOK", "/books/Andy Weir/Project Hail Mary/Project Hail Mary.m4b")],
            metadata={"isbn13": HAIL_MARY_ISBN},
            readStatus="READING",
            lastReadTime="2026-12-20T10:00:00Z",
            # 20,000 s into a 58,000 s book.
            audiobookProgress={"positionMs": 20_000_000, "trackIndex": 0, "percentage": 34.5},
        ),
        _book(
            RAMA,
            "Rendezvous with Rama",
            ["Arthur C. Clarke"],
            [_file("EPUB", "/books/Arthur C. Clarke/Rendezvous with Rama/rama.epub")],
            readStatus="READ",
            dateFinished="2026-11-01T08:00:00Z",
            lastReadTime="2026-11-01T08:00:00Z",
            personalRating=4,
            shelves=[{"id": 1, "name": "Favourites", "userId": 1, "publicShelf": False}],
        ),
        _book(
            ARMADA,
            "Armada",
            ["Ernest Cline"],
            [_file("AUDIOBOOK", "/books/Ernest Cline/Armada")],
            metadata={"asin": ARMADA_ASIN},
            readStatus="UNREAD",
            lastReadTime="2026-12-01T09:00:00Z",
            shelves=[
                {"id": 1, "name": "Favourites", "userId": 1, "publicShelf": False},
                {"id": 2, "name": "Road trip", "userId": 1, "publicShelf": False},
            ],
        ),
        _book(
            RAMA_TWO,
            "Rama II",
            ["Arthur C. Clarke"],
            [_file("PDF", "/books/Arthur C. Clarke/Rama II/rama2.pdf")],
            metadata={"isbn10": RAMA_TWO_ISBN10},
            readStatus="PAUSED",
            lastReadTime="2026-12-10T21:00:00Z",
            pdfProgress={"page": 12, "percentage": 30.0},
        ),
        _book(
            MISSING,
            "A Book Bookend Lacks",
            ["Nobody Real"],
            [_file("EPUB", "/books/Nobody Real/A Book Bookend Lacks/lacks.epub")],
            readStatus="READ",
            dateFinished="2026-10-01T08:00:00Z",
        ),
        _book(
            UNSURE,
            "The Lone File",
            ["Someone Else"],
            [_file("AUDIOBOOK", "/elsewhere/lone.mp3")],
            readStatus="READING",
            lastReadTime="2026-12-21T10:00:00Z",
            audiobookProgress={"positionMs": 600_000, "trackIndex": 0, "percentage": 16.7},
        ),
        _book(
            UNREAD,
            "Never Opened",
            ["Nobody Real"],
            [_file("EPUB", "/books/Nobody Real/Never Opened/never.epub")],
            readStatus="UNREAD",
        ),
    ]


def bookmarks() -> dict[int, list[dict]]:
    return {
        ARMADA: [
            # 61 s into the second of its three tracks.
            {
                "id": 1,
                "bookId": ARMADA,
                "positionMs": 61_000,
                "trackIndex": 1,
                "title": "The drone fight",
                "notes": "",
            },
        ],
        RAMA_TWO: [{"id": 2, "bookId": RAMA_TWO, "pageNumber": 5, "title": "The map", "notes": "Look again"}],
        HAIL_MARY: [],
    }


class FakeBookLore:
    def __init__(self):
        self.books = books()
        self.bookmarks = bookmarks()
        self.calls: list[tuple[str, str]] = []
        self.no_bookmarks = False  # an older BookLore, without them
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        if request.method == "POST" and path == "/api/v1/auth/login":
            body = json.loads(request.content or b"{}")
            if body.get("username") != USER or body.get("password") != PASSWORD:
                return httpx.Response(401, json={"message": "Invalid credentials"})
            return httpx.Response(
                200, json={"accessToken": TOKEN, "refreshToken": "made-up-refresh", "expires": 3600}
            )
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401)
        if request.method != "GET":
            return httpx.Response(405)
        if path == "/api/v1/books":
            return httpx.Response(200, json=self.books)
        if path.startswith("/api/v1/bookmarks/book/"):
            if self.no_bookmarks:
                return httpx.Response(404)
            return httpx.Response(200, json=self.bookmarks.get(int(path.rsplit("/", 1)[-1]), []))
        return httpx.Response(404)

    def writes(self) -> list[tuple[str, str]]:
        """Every call that wasn't a read (signing in aside)."""
        return [c for c in self.calls if c[0] != "GET" and c[1] != "/api/v1/auth/login"]
