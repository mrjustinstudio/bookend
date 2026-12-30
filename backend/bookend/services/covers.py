"""Cover pictures from elsewhere: Audiobookshelf's cover search finds them on
Open Library, Audible, iTunes, Google and so on. Bookend's pages only show
pictures from Bookend itself, so each found picture is passed through Bookend,
named by a token for its address. Only addresses a cover search returned get a
token: Bookend never fetches an address someone just typed in.
"""

from __future__ import annotations

import hashlib
import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from ..words import tr
from .versions import TimedCache

# What the cover search can ask (Audiobookshelf's names); "best" is Google,
# Fantlab and Audible together, "all" every one of them.
PROVIDERS = ("best", "all", "openlibrary", "audible", "itunes", "google", "audiobookcovers")
MAX_PICTURE = 10 * 1024 * 1024
FETCH_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
_found = TimedCache(seconds=6 * 3600, size=5000)


class PictureError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def remember(url: str) -> str:
    """A token for a found picture's address (the same address, the same token)."""
    token = hashlib.sha256(url.encode()).hexdigest()[:32]
    _found.put(token, url)
    return token


def found_url(token: str) -> str | None:
    return _found.get(token)


def picture_kind(content: bytes) -> str | None:
    """What kind of picture the bytes are, from their first bytes, or None."""
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    if content[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None


def _public(host: str) -> bool:
    """Whether every address the name points at is out on the internet (not
    this server, the home network or a cloud's private addresses)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return False
    return bool(infos)


def _check(request: httpx.Request) -> None:
    url = request.url
    if url.scheme not in ("http", "https") or not url.host or not _public(url.host):
        raise PictureError(tr("That picture isn't on a public website."), 400)


def fetch(url: str, *, transport: httpx.BaseTransport | None = None) -> tuple[bytes, str]:
    """A found picture's bytes and kind. Only public addresses, at most 10 MB,
    and only real pictures (checked by their first bytes)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise PictureError(tr("That picture isn't on a public website."), 400)
    hooks = {"request": [_check]} if transport is None else {}
    try:
        with (
            httpx.Client(
                timeout=FETCH_TIMEOUT,
                follow_redirects=True,
                max_redirects=3,
                transport=transport,
                event_hooks=hooks,
                headers={"User-Agent": "Bookend"},
            ) as http,
            http.stream("GET", url) as r,
        ):
            if r.status_code >= 400:
                raise PictureError(tr("The picture's website answered {status}.", status=r.status_code))
            chunks, size = [], 0
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > MAX_PICTURE:
                    raise PictureError(tr("That picture is bigger than 10 MB."), 413)
                chunks.append(chunk)
    except httpx.HTTPError as e:
        raise PictureError(tr("Couldn't get that picture.")) from e
    content = b"".join(chunks)
    kind = picture_kind(content)
    if kind is None:
        raise PictureError(tr("That isn't a picture Bookend can show (JPEG, PNG, WebP or GIF)."), 415)
    return content, kind


def search(abs_, title: str, author: str, provider: str) -> list[dict]:
    """Cover pictures for a title and author from Audiobookshelf's cover search,
    each with the Bookend address that shows it."""
    data = abs_.slow("GET", "/api/search/covers", title=title, author=author, provider=provider, timeout=60.0)
    out = []
    for url in (data or {}).get("results") or []:
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            token = remember(url)
            out.append(
                {"token": token, "picture": f"/api/covers/found/{token}", "from": urlparse(url).hostname}
            )
    return out
