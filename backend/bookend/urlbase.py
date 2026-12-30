"""Bookend under a path behind a reverse proxy (BOOKEND_URL_BASE, like
/bookend for https://example.com/bookend). Empty, the default, is the root,
and then nothing here changes anything.

The path comes off each request before the rest of Bookend sees it, so the
routes, the web app's files and every check work as they do at the root.
Addresses the server hands out in its JSON (covers, audio, pages) stay as
they are, from the root of Bookend: the phone and TV apps put them after the
server address they were given, which already ends in the path, and the
website puts its own base in front. Only addresses the browser follows
directly (redirects, links in the server's own pages) get the base here."""

from __future__ import annotations

from starlette.types import ASGIApp, Receive, Scope, Send

from .config import settings


def link(path: str) -> str:
    """``path`` (from the root of Bookend, like /reader/1) as the browser
    should ask for it."""
    return f"{settings.url_base}{path}"


def in_html(html: str) -> str:
    """A page of the server's own (privacy, API docs) with its links to
    Bookend's files moved under the base. Links within the page (#...) and
    to other sites are left alone."""
    base = settings.url_base
    if not base:
        return html
    return html.replace(' href="/', f' href="{base}/').replace(' src="/', f' src="{base}/')


class UrlBase:
    """Takes the base off the front of each request's path. A request
    without it is answered too: a proxy that takes the path off itself, and
    checks on Bookend's own port (the container's health check), still work."""

    def __init__(self, app: ASGIApp, base: str = ""):
        self.app = app
        self.base = base
        self.raw = base.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        base = self.base
        if base and scope["type"] in ("http", "websocket"):
            path = scope["path"]
            if path == base or path.startswith(f"{base}/"):
                scope = dict(scope)
                rest = path[len(base) :] or "/"
                scope["path"] = rest
                raw = scope.get("raw_path")
                if isinstance(raw, bytes):
                    if raw.startswith(self.raw):
                        scope["raw_path"] = raw[len(self.raw) :] or b"/"
                    else:
                        scope["raw_path"] = rest.encode()
        await self.app(scope, receive, send)
