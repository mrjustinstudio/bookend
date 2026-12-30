"""Navidrome, through the Subsonic API (OpenSubsonic): Bookend's music.

An admin connects Navidrome on the Connections page with its address and a
Navidrome account; Bookend plays from it for everyone who sees music, and
keeps each person's limits itself (services/limits.py). Every request is
signed the Subsonic way: a fresh salt and md5(password + salt), so the
password itself never goes over the wire. Addresses with the signature in
them are never logged.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Iterator
from typing import Any

import httpx

from ..addresses import web_address
from ..words import tr

API_VERSION = "1.16.1"
CLIENT = "Bookend"
TIMEOUT = httpx.Timeout(15.0, connect=5.0)
STREAM_TIMEOUT = httpx.Timeout(30.0, connect=5.0, read=60.0)
# Subsonic's error codes Bookend tells apart.
WRONG_LOGIN, NOT_ALLOWED, NOT_FOUND = 40, 50, 70


class NavidromeError(Exception):
    def __init__(self, message: str, status: int = 502, code: int | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


def clean_url(url: str) -> str:
    """The address as typed, checked: http or https, no query, no slash at
    the end. ValueError when it isn't an address."""
    url = (url or "").strip().rstrip("/")
    parts = web_address(url)
    if parts is None:
        raise ValueError(tr("Type Navidrome's whole address, starting with http:// or https://."))
    if parts.query or parts.fragment or parts.userinfo:
        raise ValueError(
            tr("Type just Navidrome's address, with nothing after a ? or #, and no password in it.")
        )
    return url


class Navidrome:
    def __init__(self, url: str, username: str, password: str, transport: Any = None):
        self.url = clean_url(url)
        self.username = username
        self._password = password
        self._client = httpx.Client(base_url=self.url, timeout=TIMEOUT, transport=transport)

    def __enter__(self) -> Navidrome:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _signed(self, params: dict) -> dict:
        salt = secrets.token_hex(8)
        # Reviewed: Subsonic's own sign-in scheme (md5 of the password and a fresh salt), the
        # only one Navidrome's Subsonic API takes. Nothing is kept as this md5, and each request
        # gets a new salt.
        # Reviewed (CodeQL weak-sensitive-data-hashing): the same reason.
        # codeql[py/weak-sensitive-data-hashing]
        # nosemgrep: python.lang.security.insecure-hash-algorithms-md5.insecure-hash-algorithm-md5, python.lang.security.audit.md5-used-as-password.md5-used-as-password
        token = hashlib.md5((self._password + salt).encode()).hexdigest()  # noqa: S324 - Subsonic's own scheme
        return {
            **{k: v for k, v in params.items() if v is not None},
            "u": self.username,
            "t": token,
            "s": salt,
            "v": API_VERSION,
            "c": CLIENT,
            "f": "json",
        }

    def call(self, view: str, **params: Any) -> dict:
        """One Subsonic call; its answer's body (inside "subsonic-response")."""
        try:
            r = self._client.get(f"/rest/{view}", params=self._signed(params))
        except httpx.TimeoutException:
            raise NavidromeError(tr("Navidrome took too long to answer."), 504) from None
        except httpx.HTTPError:
            raise NavidromeError(tr("Bookend couldn't reach Navidrome."), 502) from None
        if r.status_code == 429:
            raise NavidromeError(tr("Navidrome is busy. Try again in a moment."), 503)
        if r.status_code >= 400:
            raise NavidromeError(tr("Navidrome answered {status}.", status=r.status_code), 502)
        try:
            body = r.json()["subsonic-response"]
        except (ValueError, KeyError, TypeError):
            raise NavidromeError(tr("That address doesn't answer like Navidrome."), 502) from None
        if body.get("status") != "ok":
            error = body.get("error") or {}
            code = error.get("code")
            if code == WRONG_LOGIN:
                raise NavidromeError(tr("Navidrome turned down the user name or password."), 502, code)
            if code == NOT_FOUND:
                raise NavidromeError(tr("Not found in Navidrome."), 404, code)
            if code == NOT_ALLOWED:
                raise NavidromeError(tr("Navidrome doesn't let this account do that."), 403, code)
            raise NavidromeError(error.get("message") or tr("Navidrome said no."), 502, code)
        return body

    def open(self, view: str, headers: dict | None = None, **params: Any) -> httpx.Response:
        """A file from Navidrome (cover art, a song), streamed: the caller
        reads it with iter_bytes() and closes it."""
        request = self._client.build_request(
            "GET", f"/rest/{view}", params=self._signed(params), headers=headers or {}, timeout=STREAM_TIMEOUT
        )
        try:
            r = self._client.send(request, stream=True)
        except httpx.TimeoutException:
            raise NavidromeError(tr("Navidrome took too long to answer."), 504) from None
        except httpx.HTTPError:
            raise NavidromeError(tr("Bookend couldn't reach Navidrome."), 502) from None
        kind = r.headers.get("content-type", "")
        if r.status_code >= 400 or kind.startswith(("application/json", "text/xml", "application/xml")):
            # Subsonic answers a failed file request with an error body.
            r.read()
            r.close()
            if r.status_code == 404:
                raise NavidromeError(tr("Not found in Navidrome."), 404)
            if r.status_code == 429:
                raise NavidromeError(tr("Navidrome is busy. Try again in a moment."), 503)
            raise NavidromeError(tr("Navidrome couldn't send that."), 404 if r.status_code < 400 else 502)
        return r

    # --- what Bookend asks for ------------------------------------------------

    def ping(self) -> dict:
        return self.call("ping")

    def artists(self) -> list[dict]:
        try:
            found = self.call("getArtists").get("artists") or {}
        except NavidromeError as e:
            if e.code == NOT_FOUND:  # Navidrome says so when no album has an artist yet
                return []
            raise
        return [a for index in found.get("index") or [] for a in index.get("artist") or []]

    def artist(self, artist_id: str) -> dict:
        return self.call("getArtist", id=artist_id).get("artist") or {}

    def albums(self, kind: str, size: int, offset: int = 0) -> list[dict]:
        found = self.call("getAlbumList2", type=kind, size=size, offset=offset).get("albumList2") or {}
        return found.get("album") or []

    def every_album(self, most: int = 50_000) -> Iterator[dict]:
        offset = 0
        while offset < most:
            page = self.albums("alphabeticalByName", 500, offset)
            yield from page
            if len(page) < 500:
                return
            offset += 500

    def album(self, album_id: str) -> dict:
        return self.call("getAlbum", id=album_id).get("album") or {}

    def song(self, song_id: str) -> dict:
        return self.call("getSong", id=song_id).get("song") or {}

    def playlists(self) -> list[dict]:
        return (self.call("getPlaylists").get("playlists") or {}).get("playlist") or []

    def playlist(self, playlist_id: str) -> dict:
        return self.call("getPlaylist", id=playlist_id).get("playlist") or {}

    def search(self, query: str, artists: int = 20, albums: int = 40, songs: int = 60) -> dict:
        found = self.call("search3", query=query, artistCount=artists, albumCount=albums, songCount=songs)
        return found.get("searchResult3") or {}

    def scrobble(self, song_id: str, submission: bool, at_ms: int | None = None) -> None:
        self.call("scrobble", id=song_id, submission="true" if submission else "false", time=at_ms)


def check(url: str, username: str, password: str, transport: Any = None) -> str:
    """Plain words on whether Bookend can play from this Navidrome;
    NavidromeError if it can't."""
    with Navidrome(url, username, password, transport) as nd:
        body = nd.ping()
        if body.get("type") and body.get("type") != "navidrome":
            server = f"{body['type']} {body.get('serverVersion') or ''}".strip()
        else:
            server = f"Navidrome {body.get('serverVersion') or ''}".strip()
        artists = len(nd.artists())
    return tr(
        "Works. {server}, signed in as {username}; {count} artists.",
        server=server,
        username=username,
        count=artists,
    )
