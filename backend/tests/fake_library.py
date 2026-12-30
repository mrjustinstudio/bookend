"""The library half of the fake Audiobookshelf: two book libraries and a
podcast one, a few books, each person's progress, covers and authors.

The kid can only see the Audiobooks library, like an ABS user whose
"libraries accessible" list leaves the others out.
"""

from __future__ import annotations

import base64
import json
import time
from urllib.parse import unquote

import httpx

from .fake_podcasts import FakePodcasts

AUDIO, EBOOKS, PODCASTS = "lib-audio", "lib-ebooks", "lib-pod"
PHM, ARMADA, RAMA, RAMA2 = "item-phm", "item-armada", "item-rama", "item-rama2"
WMA = "item-wma"  # an audiobook in a type browsers can't play
SOLO = "item-solo"  # one file, no chapter marks
EBOOK_BYTES = bytes(range(256)) * 2
AUDIO_BYTES = bytes(range(256)) * 4  # every audio file: 1,024 bytes
WEIR, CLARKE = "author-weir", "author-clarke"
RAMA_SERIES = "series-rama"


def _book(item_id, library_id, title, author, *, tracks=1, duration=0.0, ebook=None, series=None, cover=True):
    authors = [{"id": author[0], "name": author[1]}]
    return {
        "id": item_id,
        "libraryId": library_id,
        "mediaType": "book",
        "addedAt": 1_765_000_000_000,
        "updatedAt": 1_765_000_000_111,
        "media": {
            "metadata": {
                "title": title,
                "subtitle": None,
                "authors": authors,
                "narrators": ["Ray Porter"] if tracks else [],
                "series": [series] if series else [],
                "description": f"About {title}.",
                "publishedYear": "2021",
                "publisher": "Ballantine",
                "genres": ["Science Fiction"],
                "language": "English",
                "asin": None,
            },
            "coverPath": "/metadata/cover.jpg" if cover else None,
            "tracks": [
                {
                    "index": i + 1,
                    "ino": str(100 + i),
                    "duration": duration / tracks,
                    "mimeType": "audio/x-ms-wma" if item_id == WMA else "audio/mpeg",
                    "metadata": {"filename": f"part{i + 1}.mp3"},
                }
                for i in range(tracks)
            ],
            "chapters": [
                {"id": 0, "start": 0, "end": 600.5, "title": "Chapter 1"},
                {"id": 1, "start": 600.5, "end": duration, "title": "Chapter 2"},
            ]
            if tracks
            else [],
            "duration": duration,
            "ebookFile": {"ino": "9", "ebookFormat": ebook, "metadata": {"size": 512000}} if ebook else None,
        },
    }


def minified(item: dict) -> dict:
    media, md = item["media"], item["media"]["metadata"]
    series = md["series"]
    return {
        **{k: v for k, v in item.items() if k != "media"},
        "media": {
            "metadata": {
                "title": md["title"],
                "subtitle": md["subtitle"],
                "authorName": ", ".join(a["name"] for a in md["authors"]),
                "narratorName": ", ".join(md["narrators"]),
                "seriesName": ", ".join(f"{s['name']} #{s['sequence']}" for s in series),
                "asin": md.get("asin"),
                "isbn": md.get("isbn"),
                "language": md.get("language"),
                "publishedYear": md.get("publishedYear"),
                "genres": list(md.get("genres") or []),
                "publisher": md.get("publisher"),
                "explicit": bool(md.get("explicit")),
            },
            "tags": list(media.get("tags") or []),
            "coverPath": media["coverPath"],
            "numTracks": len(media["tracks"]),
            "numAudioFiles": len(media["tracks"]),
            "numChapters": len(media["chapters"]),
            "duration": media["duration"],
            "ebookFormat": (media["ebookFile"] or {}).get("ebookFormat"),
        },
    }


class FakeLibrary:
    def __init__(self):
        self.libraries = [
            {"id": AUDIO, "name": "Audiobooks", "mediaType": "book", "icon": "audiobookshelf"},
            {"id": EBOOKS, "name": "eBooks", "mediaType": "book", "icon": "books-1"},
            {"id": PODCASTS, "name": "Podcasts", "mediaType": "podcast", "icon": "podcast"},
        ]
        rama = {"id": RAMA_SERIES, "name": "Rama", "sequence": "1"}
        self.items = {
            PHM: _book(PHM, AUDIO, "Project Hail Mary", (WEIR, "Andy Weir"), tracks=1, duration=58_000.0),
            ARMADA: _book(
                ARMADA, AUDIO, "Armada", ("author-cline", "Ernest Cline"), tracks=3, duration=43_000
            ),
            RAMA: _book(
                RAMA,
                EBOOKS,
                "Rendezvous with Rama",
                (CLARKE, "Arthur C. Clarke"),
                tracks=0,
                ebook="epub",
                series=rama,
            ),
            RAMA2: _book(
                RAMA2,
                EBOOKS,
                "Rama II",
                (CLARKE, "Arthur C. Clarke"),
                tracks=0,
                ebook="pdf",
                series={**rama, "sequence": "2"},
                cover=False,
            ),
        }
        # Libraries each user may see (None: all).
        self.access = {"u-root": None, "u-kid": [AUDIO], "u-guest": [AUDIO]}
        self.progress: dict[str, dict[str, dict]] = {
            "u-root": {
                PHM: {
                    "libraryItemId": PHM,
                    "episodeId": None,
                    "progress": 0.25,
                    "currentTime": 14_500.0,
                    "isFinished": False,
                    "ebookProgress": 0,
                    "lastUpdate": 1_765_100_000_000,
                },
                RAMA: {
                    "libraryItemId": RAMA,
                    "episodeId": None,
                    "progress": 0,
                    "currentTime": 0,
                    "isFinished": False,
                    "ebookProgress": 0.4,
                    "lastUpdate": 1_765_200_000_000,
                },
            },
            "u-kid": {},
            "u-guest": {},
        }
        self.params: dict[str, dict] = {}
        # Open listening sessions, as ABS keeps them in memory.
        self.sessions: dict[str, dict] = {}
        self.play_bodies: list[dict] = []
        self.listened: dict[str, float] = {}
        self._session_n = 0
        # Who may change books (ABS's "update" permission).
        self.can_update = {"u-root": True}
        # Audnexus's chapter lists, by ASIN, as ABS passes them on.
        self.audible: dict[str, dict] = {}
        self.chapter_lookups: list[dict] = []
        self.chapter_saves: list[dict] = []
        # Audible's search results (ABS's book search), what was asked, and
        # media changes (ASINs saved on books).
        self.book_search: list[dict] = []
        # What Audible answers through ABS's search when descriptions are looked
        # up (None: the usual answer, self.book_search).
        self.audible_descriptions: list[dict] | None = None
        self.book_searches: list[dict] = []
        self.book_search_fails = False
        # Like Audible's own search: only results whose title and author hold
        # the words asked for (off unless a test turns it on).
        self.book_search_strict = False
        self.media_updates: list[dict] = []
        # ABS's Match: what it was asked, and (to test a bad answer) an ASIN
        # it matches to instead of the one asked for.
        self.match_calls: list[dict] = []
        self.match_gives: dict[str, str] = {}
        self.covers_removed: list[str] = []
        # ABS's cover search (what it was asked, what it finds) and covers set.
        self.cover_searches: list[dict] = []
        self.cover_results = [
            "https://covers.openlibrary.org/b/id/1-L.jpg",
            "https://m.media-amazon.com/images/I/2.jpg",
        ]
        self.cover_sets: list[dict] = []
        # ABS collections, by id (one library each, books in order), and the
        # calls that changed them.
        self.collections: dict[str, dict] = {}
        self.collection_calls: list[tuple[str, str, dict]] = []
        self._collection_n = 0
        # Who may delete (ABS's "delete" permission).
        self.can_delete = {"u-root": True}
        # The podcast library's shows and episodes (tests/fake_podcasts.py).
        self.podcasts = FakePodcasts(PODCASTS)

    def add_book_without_chapters(
        self,
        asin: str | None = "B08G9PRS1K",
        duration: float = 3_600.0,
        *,
        item_id: str = SOLO,
        cover: bool = True,
        added_at: int = 1_765_000_000_000,
    ) -> str:
        """A one-file audiobook with no chapter marks, and Audible's list for it:
        a 2 s "This is Audible" intro, three chapters and a 3 s outro."""
        item = _book(
            item_id, AUDIO, "The Lone File", (WEIR, "Andy Weir"), tracks=1, duration=duration, cover=cover
        )
        item["media"]["chapters"] = []
        item["media"]["metadata"]["asin"] = asin
        item["addedAt"] = added_at
        self.items[item_id] = item
        self.audible["B08G9PRS1K"] = {
            "asin": "B08G9PRS1K",
            "brandIntroDurationMs": 2_000,
            "brandOutroDurationMs": 3_000,
            "chapters": [
                {"lengthMs": 62_000, "startOffsetMs": 0, "startOffsetSec": 0, "title": "Opening Credits"},
                {"lengthMs": 1_800_000, "startOffsetMs": 62_000, "startOffsetSec": 62, "title": "Chapter 1"},
                {
                    "lengthMs": 1_743_000,
                    "startOffsetMs": 1_862_000,
                    "startOffsetSec": 1862,
                    "title": "Chapter 2",
                },
            ],
            "isAccurate": True,
            "region": "us",
            "runtimeLengthMs": 3_605_000,
            "runtimeLengthSec": 3605,
        }
        # What Audible's search finds for it, in Audible's order (not by
        # length): an abridged one, the right one, another narrator's, a
        # repeat and one without a proper ASIN.
        self.book_search = [
            {
                "title": "The Lone File (Abridged)",
                "author": "Andy Weir",
                "narrator": "Someone Quick",
                "asin": "B000ABRIDG",
                "duration": 31,
                "abridged": True,
                "cover": "https://m.media-amazon.com/images/I/41abc._SL500_.jpg",
            },
            {
                "title": "The Lone File",
                "subtitle": "A Novel",
                "author": "Andy Weir",
                "narrator": "Ray Porter",
                "asin": "B08G9PRS1K",
                "duration": 60,
                "publishedYear": "2021",
                "cover": "https://m.media-amazon.com/images/I/51Cs5y+1bFL._SL500_.jpg",
            },
            {
                "title": "The Lone File",
                "author": "Andy Weir",
                "narrator": "Someone Else",
                "asin": "b0other123",
                "duration": 75,
                "cover": "https://pictures.example/cover.jpg",
            },
            {"title": "The Lone File", "asin": "B08G9PRS1K", "duration": 60},
            {"title": "Not a book", "asin": "nope", "duration": 60},
        ]
        return item_id

    def _search_books(self, request: httpx.Request) -> httpx.Response:
        """GET /api/search/books, as ABS 2.38 answers it: a list, empty
        without a title."""
        params = dict(request.url.params)
        self.book_searches.append(params)
        if self.book_search_fails:
            return httpx.Response(500, json={"error": "Internal server error"})
        if (
            params.get("provider") == "audible"
            and self.audible_descriptions is not None
            and params.get("title")
        ):
            return httpx.Response(200, json=self.audible_descriptions)
        if not params.get("title") or not params.get("provider", "").startswith("audible"):
            return httpx.Response(200, json=[])
        if self.book_search_strict:
            title, author = params["title"].casefold(), params.get("author", "").casefold()
            found = [
                r
                for r in self.book_search
                if title in str(r.get("title", "")).casefold()
                and author in str(r.get("author", "")).casefold()
            ]
            return httpx.Response(200, json=found)
        return httpx.Response(200, json=self.book_search)

    def _expanded(self, c: dict, user_id: str) -> dict:
        return {**c, "books": [self.items[i] for i in c["books"] if i in self.items]}

    def _collection_call(self, request: httpx.Request, user_id: str, rest: list[str]) -> httpx.Response:
        """ABS 2.38's CollectionController: canUpdate to change, canDelete to
        delete a whole collection, books only from the collection's library."""
        method = request.method
        body = json.loads(request.content or b"{}") if request.content else {}
        self.collection_calls.append((method, "/".join(rest), body))
        if method == "DELETE" and len(rest) == 1:
            if not self.can_delete.get(user_id):
                return httpx.Response(403, text="Forbidden")
        elif method in ("POST", "PATCH", "DELETE") and not self.can_update.get(user_id):
            return httpx.Response(403, text="Forbidden")
        if not rest and method == "POST":
            lib = body.get("libraryId")
            books = [b for b in body.get("books") or [] if isinstance(b, str)]
            if not body.get("name") or not lib or not books:
                return httpx.Response(400, text="Invalid collection data")
            if not self._can_see(user_id, lib):
                return httpx.Response(403)
            if any(self.items.get(b, {}).get("libraryId") != lib for b in books):
                return httpx.Response(400, text="Invalid collection data. Invalid books")
            self._collection_n += 1
            cid = f"col-{self._collection_n}"
            self.collections[cid] = {
                "id": cid,
                "libraryId": lib,
                "name": body["name"],
                "description": body.get("description"),
                "books": books,
            }
            return httpx.Response(200, json=self._expanded(self.collections[cid], user_id))
        c = self.collections.get(rest[0]) if rest else None
        if c is None:
            return httpx.Response(404, text="Collection not found")
        if len(rest) == 1 and method == "GET":
            return httpx.Response(200, json=self._expanded(c, user_id))
        if len(rest) == 1 and method == "PATCH":
            if isinstance(body.get("name"), str):
                c["name"] = body["name"]
            if "description" in body:
                c["description"] = body["description"]
            if body.get("books"):
                order = body["books"]
                c["books"] = sorted(c["books"], key=lambda b: order.index(b) if b in order else -1)
            return httpx.Response(200, json=self._expanded(c, user_id))
        if len(rest) == 1 and method == "DELETE":
            del self.collections[c["id"]]
            return httpx.Response(200)
        if rest[1:] == ["batch", "add"]:
            ok = [
                b for b in body.get("books") or [] if self.items.get(b, {}).get("libraryId") == c["libraryId"]
            ]
            if not ok:
                return httpx.Response(400, text="Invalid request body")
            c["books"] += [b for b in ok if b not in c["books"]]
            return httpx.Response(200, json=self._expanded(c, user_id))
        if rest[1:] == ["batch", "remove"]:
            gone = body.get("books")
            if not gone:
                return httpx.Response(500)
            c["books"] = [b for b in c["books"] if b not in gone]
            return httpx.Response(200, json=self._expanded(c, user_id))
        if rest[1:] == ["book"] and method == "POST":
            book = self.items.get(body.get("id"))
            if book is None:
                return httpx.Response(404, text="Book not found")
            if book["libraryId"] != c["libraryId"]:
                return httpx.Response(400, text="Book in different library")
            if book["id"] in c["books"]:
                return httpx.Response(400, text="Book already in collection")
            c["books"].append(book["id"])
            return httpx.Response(200, json=self._expanded(c, user_id))
        if rest[1:2] == ["book"] and len(rest) == 3 and method == "DELETE":
            c["books"] = [b for b in c["books"] if b != rest[2]]
            return httpx.Response(200, json=self._expanded(c, user_id))
        return httpx.Response(404)

    def _update_media(self, request: httpx.Request, user_id: str, item: dict) -> httpx.Response:
        """PATCH /api/items/:id/media, the book fields as ABS 2.38 takes them
        (Book.updateFromRequest, then authors and series by name)."""
        if not self.can_update.get(user_id):
            return httpx.Response(403, text="Forbidden")
        body = json.loads(request.content or b"{}")
        self.media_updates.append({"item": item["id"], "user": user_id, "body": body})
        md = item["media"]["metadata"]
        meta = body.get("metadata") or {}
        changed = False
        for key in (
            "title",
            "subtitle",
            "publishedYear",
            "publisher",
            "description",
            "isbn",
            "asin",
            "language",
        ):
            if key not in meta:
                continue
            value = meta[key]
            if (value is None or isinstance(value, str)) and md.get(key) != value:
                md[key] = value or None
                changed = True
        for key in ("explicit", "abridged"):
            if key in meta and bool(md.get(key)) != bool(meta[key]):
                md[key] = bool(meta[key])
                changed = True
        for key in ("narrators", "genres"):
            value = meta.get(key)
            if isinstance(value, list) and all(isinstance(v, str) for v in value) and md.get(key) != value:
                md[key] = value
                changed = True
        if isinstance(meta.get("authors"), list):
            names = [
                a["name"].strip()
                for a in meta["authors"]
                if isinstance(a.get("name"), str) and a["name"].strip()
            ]
            md["authors"] = [{"id": f"author-{n.lower().replace(' ', '-')}", "name": n} for n in names]
            changed = True
        if isinstance(meta.get("series"), list):
            md["series"] = [
                {"id": f"series-{s['name'].lower()}", "name": s["name"], "sequence": s.get("sequence")}
                for s in meta["series"]
            ]
            changed = True
        if isinstance(body.get("tags"), list):
            item["media"]["tags"] = body["tags"]
            changed = True
        return httpx.Response(200, json={"updated": changed, "libraryItem": item})

    def _match(self, request: httpx.Request, user_id: str, item: dict) -> httpx.Response:
        """POST /api/items/:id/match, as ABS 2.38's quick match does it with
        overrideDetails and overrideCover off: the details for that ASIN
        fill only empty fields, and a cover only when the book has none."""
        if not self.can_update.get(user_id):
            return httpx.Response(403, text="Forbidden")
        body = json.loads(request.content or b"{}")
        self.match_calls.append({"item": item["id"], "user": user_id, "body": body})
        asin = self.match_gives.get(body.get("asin"), body.get("asin"))
        found = next(
            (r for r in self.book_search if str(r.get("asin", "")).upper() == str(asin).upper()), None
        )
        if found is None:
            return httpx.Response(200, json={"warning": "No audible match found"})
        md = item["media"]["metadata"]
        fills = {
            "title": found.get("title"),
            "subtitle": found.get("subtitle"),
            "description": f"Audible's words about {found.get('title')}.",
            "publisher": "Audible Studios",
            "publishedYear": found.get("publishedYear"),
            "language": "English",
            "asin": str(found["asin"]).upper(),
        }
        for key, value in fills.items():
            if value and not md.get(key):
                md[key] = value
        if not md.get("narrators") and found.get("narrator"):
            md["narrators"] = [found["narrator"]]
        if not md.get("genres"):
            md["genres"] = ["Science Fiction"]
        if not item["media"]["coverPath"] and found.get("cover"):
            item["media"]["coverPath"] = f"/metadata/items/{item['id']}/cover.jpg"
        item["updatedAt"] += 1
        return httpx.Response(200, json={"updated": True, "libraryItem": item})

    def _find_chapters(self, request: httpx.Request) -> httpx.Response:
        """GET /api/search/chapters, as ABS 2.38 answers it: problems come back
        as 200 with an "error" field."""
        asin = request.url.params.get("asin", "")
        region = request.url.params.get("region", "us").lower()
        self.chapter_lookups.append({"asin": asin, "region": region})
        if len(asin) != 10 or not asin.upper().isalnum():
            return httpx.Response(200, json={"error": "Invalid ASIN", "stringKey": "MessageInvalidAsin"})
        found = self.audible.get(asin.upper())
        if found is None or region != "us":
            return httpx.Response(
                200, json={"error": "Chapters not found", "stringKey": "MessageChaptersNotFound"}
            )
        return httpx.Response(200, json=found)

    def _save_chapters(self, request: httpx.Request, user_id: str, item: dict) -> httpx.Response:
        """POST /api/items/:id/chapters, checked the way ABS 2.38 checks it."""
        if not self.can_update.get(user_id):
            return httpx.Response(403, text="Forbidden")
        if not item["media"]["tracks"]:
            return httpx.Response(500, text="Internal Server Error")
        body = json.loads(request.content or b"{}")
        chapters = body.get("chapters")
        if not isinstance(chapters, list) or any(
            not isinstance(c.get("title"), str)
            or not c["title"]
            or not isinstance(c.get("start"), (int, float))
            or not isinstance(c.get("end"), (int, float))
            for c in chapters
        ):
            return httpx.Response(400, text="Bad Request")
        self.chapter_saves.append({"item": item["id"], "user": user_id, "chapters": chapters})
        new = [
            {"id": n, "title": c["title"], "start": c["start"], "end": c["end"]}
            for n, c in enumerate(chapters)
        ]
        changed = new != item["media"]["chapters"]
        item["media"]["chapters"] = new
        return httpx.Response(200, json={"success": True, "updated": changed})

    def add_old_recording(self) -> None:
        """A book whose audio browsers can't play, so ABS converts it."""
        self.items[WMA] = _book(WMA, AUDIO, "Old Recording", (WEIR, "Andy Weir"), tracks=1, duration=100.0)

    # --- listening ----------------------------------------------------------------

    def _play(self, request: httpx.Request, user_id: str, item: dict) -> httpx.Response:
        media = item["media"]
        if not media["tracks"]:
            return httpx.Response(404)
        body = json.loads(request.content or b"{}")
        self.play_bodies.append({**body, "user-agent": request.headers.get("user-agent")})
        direct = body.get("forceDirectPlay") or all(
            t["mimeType"] in body.get("supportedMimeTypes", []) for t in media["tracks"]
        )
        self._session_n += 1
        sid = f"play-{self._session_n}"
        progress = self.progress[user_id].get(item["id"]) or {}
        start = 0 if progress.get("isFinished") else progress.get("currentTime", 0)
        if direct:
            offset, tracks = 0.0, []
            for t in media["tracks"]:
                tracks.append(
                    {
                        **t,
                        "startOffset": offset,
                        "title": t["metadata"]["filename"],
                        "contentUrl": f"/api/items/{item['id']}/file/{t['ino']}",
                    }
                )
                offset += t["duration"]
        else:
            tracks = [
                {
                    "index": 0,
                    "startOffset": 0,
                    "duration": media["duration"],
                    "title": "output",
                    "contentUrl": f"/hls/{sid}/output.m3u8",
                    "mimeType": "application/vnd.apple.mpegurl",
                }
            ]
        self.sessions[sid] = {"user": user_id, "item": item["id"], "converted": not direct}
        md = media["metadata"]
        return httpx.Response(
            200,
            json={
                "id": sid,
                "userId": user_id,
                "libraryItemId": item["id"],
                "displayTitle": md["title"],
                "displayAuthor": ", ".join(a["name"] for a in md["authors"]),
                "duration": media["duration"],
                "playMethod": 0 if direct else 2,
                "startTime": start,
                "currentTime": start,
                "chapters": media["chapters"],
                "audioTracks": tracks,
                "libraryItem": item,
            },
        )

    def _session_call(self, request: httpx.Request, user_id: str, sid: str, what: str) -> httpx.Response:
        session = self.sessions.get(sid)
        if session is None:
            return httpx.Response(404)
        if session["user"] != user_id:
            return httpx.Response(403)
        body = json.loads(request.content or b"{}")
        if body:
            episode = session.get("episode")
            key = f"{session['item']}/{episode}" if episode else session["item"]
            p = self.progress[user_id].setdefault(
                key,
                {"libraryItemId": session["item"], "episodeId": episode, "progress": 0, "ebookProgress": 0},
            )
            p["currentTime"] = body["currentTime"]
            p["lastUpdate"] = int(time.time() * 1000)
            self.listened[sid] = self.listened.get(sid, 0) + body.get("timeListened", 0)
        if what == "close":
            del self.sessions[sid]
        return httpx.Response(200, text="OK")

    def audio(self, request: httpx.Request) -> httpx.Response:
        """An audio file, with byte ranges like Express's sendFile."""
        data = AUDIO_BYTES
        headers = {"content-type": "audio/mpeg", "accept-ranges": "bytes", "etag": '"abc"'}
        wanted = request.headers.get("range")
        if not wanted:
            return httpx.Response(200, content=data, headers=headers)
        first, _, last = wanted.removeprefix("bytes=").partition("-")
        first = int(first)
        last = int(last) if last else len(data) - 1
        if first >= len(data):
            return httpx.Response(416, headers={"content-range": f"bytes */{len(data)}"})
        last = min(last, len(data) - 1)
        headers["content-range"] = f"bytes {first}-{last}/{len(data)}"
        return httpx.Response(206, content=data[first : last + 1], headers=headers)

    def ebook(self, request: httpx.Request, item: dict) -> httpx.Response:
        """The item's ebook file, as ABS's sendFile gives it."""
        ebook = item["media"]["ebookFile"]
        if not ebook:
            return httpx.Response(404, text="Not found")
        kind = {"epub": "application/epub+zip", "pdf": "application/pdf"}[ebook["ebookFormat"]]
        headers = {
            "content-type": kind,
            "accept-ranges": "bytes",
            "last-modified": "Wed, 10 Dec 2026 10:00:00 GMT",
        }
        data = EBOOK_BYTES
        wanted = request.headers.get("range")
        if not wanted:
            return httpx.Response(200, content=data, headers=headers)
        first, _, last = wanted.removeprefix("bytes=").partition("-")
        last = int(last) if last else len(data) - 1
        headers["content-range"] = f"bytes {first}-{last}/{len(data)}"
        return httpx.Response(206, content=data[int(first) : last + 1], headers=headers)

    def hls(self, request: httpx.Request) -> httpx.Response:
        """ABS's converted streams: no sign-in, only the session id."""
        _, _, sid, name = request.url.path.split("/", 3)
        session = self.sessions.get(sid)
        if session is None or not session["converted"]:
            return httpx.Response(404)
        if name == "output.m3u8":
            return httpx.Response(
                200,
                text="#EXTM3U\n#EXTINF:6.0,\noutput-0.ts\n",
                headers={"content-type": "application/vnd.apple.mpegurl"},
            )
        if name == "output-0.ts":
            return httpx.Response(200, content=b"ts-bytes", headers={"content-type": "video/mp2t"})
        return httpx.Response(404)

    def _can_see(self, user_id: str, library_id: str) -> bool:
        allowed = self.access.get(user_id)
        return allowed is None or library_id in allowed

    def _visible_items(self, user_id: str, library_id: str) -> list[dict]:
        return [
            i
            for i in self.items.values()
            if i["libraryId"] == library_id and self._can_see(user_id, library_id)
        ]

    def handle(self, request: httpx.Request, user_id: str) -> httpx.Response:
        path, method = request.url.path, request.method
        parts = path.strip("/").split("/")  # ["api", ...]
        self.params[path] = dict(request.url.params)
        answer = self.podcasts.handle(self, request, user_id)
        if answer is not None:
            return answer

        if method == "GET" and path == "/api/libraries":
            libs = [lib for lib in self.libraries if self._can_see(user_id, lib["id"])]
            return httpx.Response(200, json={"libraries": libs})

        if method == "GET" and path == "/api/me/progress":
            return httpx.Response(200, json={"mediaProgress": list(self.progress[user_id].values())})

        if method == "PATCH" and parts[:3] == ["api", "me", "progress"] and len(parts) == 4:
            body = json.loads(request.content)
            p = self.progress[user_id].setdefault(
                parts[3],
                {
                    "id": f"progress-{parts[3]}",
                    "libraryItemId": parts[3],
                    "progress": 0,
                    "currentTime": 0,
                    "ebookProgress": 0,
                },
            )
            if "isFinished" in body:
                p["isFinished"] = body["isFinished"]
                p["progress"] = 1 if body["isFinished"] else p["progress"]
            for key in ("currentTime", "progress", "duration", "ebookLocation", "ebookProgress"):
                if key in body:
                    p[key] = body[key]
            p["lastUpdate"] = int(time.time() * 1000)
            return httpx.Response(200, text="OK")  # Express's sendStatus(200)

        if method == "DELETE" and parts[:3] == ["api", "me", "progress"] and len(parts) == 4:
            # By the progress's own id, not the book's.
            mine = self.progress[user_id]
            found = next((k for k, v in mine.items() if v.get("id") == parts[3]), None)
            if found is None:
                return httpx.Response(404)
            del mine[found]
            return httpx.Response(200)

        if method == "GET" and parts[:3] == ["api", "me", "progress"] and len(parts) == 4:
            p = self.progress[user_id].get(parts[3])
            return httpx.Response(200, json=p) if p else httpx.Response(404)

        if method == "POST" and parts[:2] == ["api", "session"] and len(parts) == 4:
            return self._session_call(request, user_id, parts[2], parts[3])

        if parts[:2] == ["api", "libraries"] and len(parts) >= 4:
            library_id, what = parts[2], parts[3]
            if not any(lib["id"] == library_id for lib in self.libraries):
                return httpx.Response(404)
            if not self._can_see(user_id, library_id):
                return httpx.Response(403)
            items = self._visible_items(user_id, library_id)
            if what == "items":
                return self._items(request, user_id, items)
            if what == "collections":
                mine = [c for c in self.collections.values() if c["libraryId"] == library_id]
                return httpx.Response(
                    200, json={"results": [self._expanded(c, user_id) for c in mine], "total": len(mine)}
                )
            if what == "personalized":
                mine = self.progress[user_id]
                listening = [minified(i) for i in items if i["id"] in mine and mine[i["id"]]["currentTime"]]
                reading = [minified(i) for i in items if i["id"] in mine and mine[i["id"]]["ebookProgress"]]
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": "continue-listening",
                            "label": "Continue Listening",
                            "type": "book",
                            "entities": listening,
                            "total": len(listening),
                        },
                        {
                            "id": "continue-reading",
                            "label": "Continue Reading",
                            "type": "book",
                            "entities": reading,
                            "total": len(reading),
                        },
                        {
                            "id": "recently-added",
                            "label": "Recently Added",
                            "type": "book",
                            "entities": [minified(i) for i in items],
                            "total": len(items),
                        },
                        {
                            "id": "recent-series",
                            "label": "Recent Series",
                            "type": "series",
                            "entities": [{"id": RAMA_SERIES, "name": "Rama"}],
                            "total": 1,
                        },
                        {"id": "discover", "label": "Discover", "type": "book", "entities": [], "total": 0},
                    ],
                )
            if what == "search":
                q = request.url.params.get("q", "").lower()
                found = [i for i in items if q in i["media"]["metadata"]["title"].lower()]
                return httpx.Response(
                    200,
                    json={
                        "book": [{"libraryItem": i} for i in found],
                        "series": [{"series": {"id": RAMA_SERIES, "name": "Rama"}, "books": []}]
                        if "rama" in q
                        else [],
                        "authors": [{"id": CLARKE, "name": "Arthur C. Clarke"}] if "clarke" in q else [],
                        "narrators": [],
                        "tags": [],
                        "genres": [],
                    },
                )

        if parts[:2] == ["api", "items"] and len(parts) >= 3:
            item = self.items.get(parts[2])
            if item is None:
                return httpx.Response(404)
            if not self._can_see(user_id, item["libraryId"]):
                return httpx.Response(403)
            if len(parts) == 3 and method == "GET":
                return httpx.Response(200, json=item)
            if parts[3:] == ["play"] and method == "POST":
                return self._play(request, user_id, item)
            if parts[3:4] == ["file"] and len(parts) == 5 and method == "GET":
                if not any(t["ino"] == parts[4] for t in item["media"]["tracks"]):
                    return httpx.Response(404)
                return self.audio(request)
            if parts[3:] == ["chapters"] and method == "POST":
                return self._save_chapters(request, user_id, item)
            if parts[3:] == ["media"] and method == "PATCH":
                return self._update_media(request, user_id, item)
            if parts[3:] == ["match"] and method == "POST":
                return self._match(request, user_id, item)
            if parts[3:] == ["cover"] and method == "DELETE":
                self.covers_removed.append(item["id"])
                item["media"]["coverPath"] = None
                return httpx.Response(200)
            if parts[3:] == ["ebook"] and method == "GET":
                return self.ebook(request, item)
            if parts[3:] == ["cover"] and method == "POST":
                # ABS 2.38 uploadCover: canUpdate and canUpload; a JSON url or a form file "cover".
                if not self.can_update.get(user_id):
                    return httpx.Response(403, text="Forbidden")
                kind = request.headers.get("content-type", "")
                if kind.startswith("application/json"):
                    url = json.loads(request.content).get("url")
                    if not url:
                        return httpx.Response(400, text="Invalid request no file or url")
                    self.cover_sets.append({"item": item["id"], "url": url})
                elif kind.startswith("multipart/form-data") and b'name="cover"' in request.content:
                    self.cover_sets.append({"item": item["id"], "file": request.content})
                else:
                    return httpx.Response(400, text="Invalid request no file or url")
                item["media"]["coverPath"] = f"/metadata/items/{item['id']}/cover.jpg"
                return httpx.Response(200, json={"success": True, "cover": item["media"]["coverPath"]})
            if parts[3:] == ["cover"]:
                if not item["media"]["coverPath"]:
                    return httpx.Response(404)
                kind = "image/webp" if request.url.params.get("format") == "webp" else "image/jpeg"
                return httpx.Response(200, content=b"\x89cover-bytes", headers={"content-type": kind})

        if parts[:2] == ["api", "collections"]:
            return self._collection_call(request, user_id, parts[2:])
        if method == "GET" and path == "/api/search/covers":
            self.cover_searches.append(dict(request.url.params))
            return httpx.Response(200, json={"results": list(self.cover_results)})
        if method == "GET" and path == "/api/search/chapters":
            return self._find_chapters(request)
        if method == "GET" and path == "/api/search/books":
            return self._search_books(request)

        if method == "GET" and parts[:2] == ["api", "series"] and len(parts) == 3:
            if parts[2] != RAMA_SERIES:
                return httpx.Response(404)
            return httpx.Response(
                200, json={"id": RAMA_SERIES, "name": "Rama", "description": "The Rama books."}
            )

        if method == "GET" and parts[:2] == ["api", "authors"] and len(parts) >= 3:
            if parts[2] != CLARKE:
                return httpx.Response(404)
            if parts[3:] == ["image"]:
                return httpx.Response(200, content=b"face", headers={"content-type": "image/jpeg"})
            books = [minified(i) for i in self._visible_items(user_id, EBOOKS)]
            return httpx.Response(
                200,
                json={
                    "id": CLARKE,
                    "name": "Arthur C. Clarke",
                    "description": "Wrote about Rama.",
                    "imagePath": "/metadata/authors/clarke.jpg",
                    "updatedAt": 5,
                    "libraryItems": books,
                    "series": [{"id": RAMA_SERIES, "name": "Rama", "items": []}],
                },
            )

        return httpx.Response(404, text="Not found")

    def _items(self, request: httpx.Request, user_id: str, items: list[dict]) -> httpx.Response:
        params = request.url.params
        flt = params.get("filter")
        if flt:
            group, _, value = flt.partition(".")
            value = base64.b64decode(unquote(value)).decode()
            mine = self.progress[user_id]
            if group == "progress":

                def state(i):
                    p = mine.get(i["id"])
                    if not p:
                        return "not-started"
                    if p.get("isFinished"):
                        return "finished"
                    return "in-progress"

                items = [i for i in items if state(i) == value]
            elif group == "series":
                items = [i for i in items if any(s["id"] == value for s in i["media"]["metadata"]["series"])]
            elif group == "issues":
                items = [i for i in items if i.get("isMissing") or i.get("isInvalid")]
        if params.get("sort") == "media.metadata.title":
            items = sorted(
                items, key=lambda i: i["media"]["metadata"]["title"], reverse=params.get("desc") == "1"
            )
        elif params.get("sort") == "addedAt":
            items = sorted(items, key=lambda i: i["addedAt"], reverse=params.get("desc") == "1")
        limit = int(params.get("limit") or 0) or len(items) or 1
        page = int(params.get("page") or 0)
        chosen = items[page * limit : (page + 1) * limit]
        return httpx.Response(
            200,
            json={
                "results": [minified(i) for i in chosen],
                "total": len(items),
                "limit": limit,
                "page": page,
            },
        )
