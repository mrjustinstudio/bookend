"""Talking to Kavita, where the comics are.

Bookend reaches Kavita with one key (pasted on the Connections page), sent
as the ``x-api-key`` header. Kavita answers as the key's user, so Bookend
sees the libraries that user sees. Reading pages through the API doesn't
change anything in Kavita; each person's place is kept in Bookend.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

log = logging.getLogger(__name__)

TIMEOUT = 20.0
# The first page of a chapter can be slow: Kavita unpacks the whole file.
PAGE_TIMEOUT = httpx.Timeout(20.0, read=90.0)

MANGA, COMIC, BOOK, IMAGE, LIGHT_NOVEL, COMIC_VINE = 0, 1, 2, 3, 4, 5
# Library types Bookend shows as comics. Books and light novels are text,
# which come from Audiobookshelf instead.
COMIC_TYPES = {MANGA, COMIC, IMAGE, COMIC_VINE}

# Kavita's numbers for "library is", and the sort orders Bookend offers.
LIBRARY_FIELD, EQUAL, AND = 19, 0, 1
SORTS = {"name": (1, True), "added": (2, False), "read": (7, False)}
LOOSE = -100000  # a volume or chapter with no number
SPECIAL_VOLUME = 100000


class KavitaError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class KavitaClient:
    def __init__(self, url: str, key: str, *, transport: httpx.BaseTransport | None = None):
        if not url.startswith(("http://", "https://")):
            raise KavitaError("Bookend doesn't know where Kavita is yet (BOOKEND_KAVITA_URL).")
        self.url = url.rstrip("/")
        self._key = key
        self._http = httpx.Client(
            base_url=self.url,
            headers={"Accept": "application/json", "x-api-key": key},
            timeout=TIMEOUT,
            transport=transport,
            follow_redirects=False,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _call(self, method: str, path: str, *, json_body=None, params=None, timeout=None) -> httpx.Response:
        try:
            r = self._http.request(
                method, path, json=json_body, params=params, timeout=timeout or httpx.USE_CLIENT_DEFAULT
            )
        except httpx.TimeoutException as e:
            raise KavitaError("Kavita didn't answer in time.") from e
        except httpx.HTTPError as e:
            log.warning("Can't reach Kavita at %s: %s", self.url, e)
            raise KavitaError("Can't reach Kavita.") from e
        if r.status_code == 401:
            raise KavitaError(
                "Kavita turned down Bookend's key. An admin can check it in Settings, under Connections.", 401
            )
        if r.status_code >= 400:
            raise KavitaError(f"Kavita answered {r.status_code}.", r.status_code)
        return r

    @staticmethod
    def _json(r: httpx.Response) -> Any:
        try:
            return r.json()
        except ValueError as e:
            raise KavitaError("Kavita sent something that isn't JSON (is the address right?).") from e

    def get(self, path: str, **params) -> Any:
        return self._json(self._call("GET", path, params=params or None))

    def post(self, path: str, body: Any = None, **params) -> httpx.Response:
        return self._call("POST", path, json_body=body, params=params or None)

    def picture(self, path: str, **params) -> tuple[bytes, str]:
        # Reader/image wants the key in the address as well as the header.
        r = self._call("GET", path, params={**params, "apiKey": self._key}, timeout=PAGE_TIMEOUT)
        kind = r.headers.get("content-type", "image/jpeg").split(";")[0]
        if not kind.startswith("image/"):
            raise KavitaError("Kavita sent something that isn't a picture.", 502)
        return r.content, kind

    # --- what Bookend asks -----------------------------------------------------

    def libraries(self) -> list[dict]:
        return self.get("/api/Library/libraries") or []

    def series_page(self, library_id: int, *, sort: str, page: int, size: int) -> tuple[list[dict], dict]:
        field, ascending = SORTS[sort]
        body = {
            "statements": [{"comparison": EQUAL, "field": LIBRARY_FIELD, "value": str(library_id)}],
            "combination": AND,
            "sortOptions": {"sortField": field, "isAscending": ascending},
            "limitTo": 0,
        }
        r = self.post("/api/Series/v2", body, PageNumber=page, PageSize=size)
        try:
            paging = json.loads(r.headers.get("pagination") or "{}")
        except ValueError:
            paging = {}
        return self._json(r) or [], paging

    def collections(self) -> list[dict]:
        """The collections this key's user sees (their own and promoted ones)."""
        return [c for c in self.get("/api/Collection", ownedOnly="false") or [] if isinstance(c, dict)]

    def collection_series(self, collection_id: int) -> list[dict]:
        """The series in one collection, in Kavita's order."""
        out: list[dict] = []
        for page in range(1, 21):
            r = self._call(
                "GET",
                "/api/Series/series-by-collection",
                params={"collectionId": collection_id, "PageNumber": page, "PageSize": 100},
            )
            items = self._json(r) or []
            out += [s for s in items if isinstance(s, dict)]
            try:
                paging = json.loads(r.headers.get("pagination") or "{}")
            except ValueError:
                paging = {}
            if not items or page >= int(paging.get("totalPages") or 1):
                break
        return out

    def series(self, series_id: int) -> dict:
        return self.get(f"/api/Series/{series_id}") or {}

    def volumes(self, series_id: int) -> list[dict]:
        return self.get("/api/Series/volumes", seriesId=series_id) or []

    def chapter_info(self, chapter_id: int) -> dict:
        return self.get("/api/Reader/chapter-info", chapterId=chapter_id) or {}

    def search(self, query: str) -> list[dict]:
        found = self.get("/api/Search/search", queryString=query) or {}
        return found.get("series") or []


def check_key(url: str, key: str, transport: Any = None) -> str:
    """What the key sees, in plain words; KavitaError if it doesn't work."""
    with KavitaClient(url, key, transport=transport) as kavita:
        libraries = kavita.libraries()
    comics = [lib["name"] for lib in libraries if lib.get("type") in COMIC_TYPES]
    if not comics:
        return "Works, but this key's Kavita user can't see any comics libraries."
    return f"Works. Comics libraries: {', '.join(comics)}."
