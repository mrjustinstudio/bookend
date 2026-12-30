"""Bindarr, the books *arr: its import lists (Hardcover and Open Library
lists, trending books and so on) feed automatic collections. Bookend only
reads them, with an API key pasted on the Connections page."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from ..words import tr

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(20.0, connect=5.0)


class BindarrError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class BindarrClient:
    def __init__(self, url: str, key: str, *, transport: httpx.BaseTransport | None = None):
        if not url:
            raise BindarrError(tr("Bindarr's address isn't set (BOOKEND_BINDARR_URL)."))
        self._http = httpx.Client(
            base_url=url.rstrip("/"),
            headers={"X-Api-Key": key, "Accept": "application/json"},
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

    def _get(self, path: str, **params) -> Any:
        try:
            r = self._http.get(path, params=params or None)
        except httpx.HTTPError as e:
            log.warning("Can't reach Bindarr: %s", e)
            raise BindarrError(tr("Can't reach Bindarr.")) from e
        if r.status_code == 401:
            raise BindarrError(tr("Bindarr turned the key down."), 401)
        if r.status_code >= 400:
            raise BindarrError(tr("Bindarr answered {status}.", status=r.status_code), r.status_code)
        try:
            return r.json()
        except ValueError as e:
            raise BindarrError(tr("Bindarr sent something that isn't JSON (is the address right?).")) from e

    def lists(self) -> list[dict]:
        """Bindarr's import lists: id, name, source."""
        out = []
        for row in self._get("/api/import-lists") or []:
            if isinstance(row, dict) and isinstance(row.get("id"), int):
                out.append(
                    {
                        "id": row["id"],
                        "name": row.get("name") or f"List {row['id']}",
                        "source": row.get("source"),
                    }
                )
        return out

    def list_books(self, list_id: int) -> list[dict]:
        """A list's books in the order Bindarr read them: title, author, isbn13."""
        rows = [r for r in self._get(f"/api/import-lists/{list_id}/items") or [] if isinstance(r, dict)]
        rows.sort(key=lambda r: r.get("id") or 0)
        return [{"title": r.get("title"), "author": r.get("author"), "isbn13": r.get("isbn13")} for r in rows]


def check_key(url: str, key: str, transport: Any = None) -> str:
    with BindarrClient(url, key, transport=transport) as bindarr:
        lists = bindarr.lists()
    if not lists:
        return tr("Works. Bindarr has no lists yet.")
    names = ", ".join(x["name"] for x in lists[:6]) + ("…" if len(lists) > 6 else "")
    return tr("Works. Lists: {names}.", names=names)
