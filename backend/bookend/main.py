from __future__ import annotations

import argparse
import hashlib
import logging
import mimetypes
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__, logbuffer, words
from . import blocked as blocked_
from .api import admin as admin_api
from .api import auth as auth_api
from .api import backups as backups_api
from .api import bookmarks as bookmarks_api
from .api import chapters as chapters_api
from .api import collections as collections_api
from .api import comics as comics_api
from .api import covers as covers_api
from .api import kindle as kindle_api
from .api import library as library_api
from .api import matching as matching_api
from .api import moving as moving_api
from .api import music as music_api
from .api import pictures as pictures_api
from .api import playback as playback_api
from .api import podcasts as podcasts_api
from .api import ratings as ratings_api
from .api import reading as reading_api
from .api import reports as reports_api
from .api import settings as settings_api
from .api import system as system_api
from .api import tv as tv_api
from .api import tv_fire as tv_fire_api
from .api import users as users_api
from .apidocs import add_api_docs
from .config import settings
from .db import SessionLocal, engine, init_db
from .login_throttle import LoginThrottle
from .migrations import BackupFailed, TooNew
from .pagepolicy import PAGE_POLICY
from .privacy import add_privacy_page
from .services import abs_socket as abs_socket_
from .services import chores as chores_
from .services import collector as collector_
from .services import connections as connections_
from .services import kindle as kindle_
from .services import matcher as matcher_
from .services import pictures as pictures_service
from .services import status as status_
from .services import stopping
from .services.tv_link import TvLinks
from .urlbase import UrlBase

log = logging.getLogger("bookend")

# Every router, each under /api. bookend/openapi.py reads them too.
API_MODULES = (
    admin_api,
    auth_api,
    backups_api,
    bookmarks_api,
    chapters_api,
    collections_api,
    comics_api,
    library_api,
    matching_api,
    moving_api,
    music_api,
    pictures_api,
    playback_api,
    podcasts_api,
    ratings_api,
    reading_api,
    reports_api,
    covers_api,
    kindle_api,
    settings_api,
    system_api,
    tv_api,
    tv_fire_api,
    users_api,
)
STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    logbuffer.install(settings.data_dir)
    try:
        schema = init_db()
    except (TooNew, BackupFailed) as e:
        # Bookend stays up and every page says why (bookend/blocked.py);
        # nothing else starts and nothing touches the database.
        log.error("Bookend %s can't start: %s", __version__, e)
        engine.dispose()
        app.state.blocked = blocked_.problem_for(e)
        yield
        return
    log.info(
        "Bookend %s started (database version %s); Audiobookshelf at %s",
        __version__,
        schema,
        settings.abs_url,
    )
    with SessionLocal() as db:
        connections_.pin_addresses(db)
    await app.state.matcher.start()
    await app.state.collector.start()
    await app.state.chores.start()
    try:
        yield
    finally:
        await app.state.chores.stop()
        await app.state.collector.stop()
        await app.state.matcher.stop()


# What Bookend's own pages may load: bookend/pagepolicy.py.
# API answers are data, never pages: if one is opened on its own (a cover, a
# file), it can't run anything.
API_POLICY = "sandbox; default-src 'none'; img-src 'self'; media-src 'self'; frame-ancestors 'none'"
# Browser features no page here uses are off (the same list as The Vault's).
# Copying (Copy diagnostics), full screen (the readers) and playing on by itself
# (the next chapter or song) are only for this site. Only names browsers know:
# an unknown one is logged as a console error.
PERMISSIONS_POLICY = ", ".join(
    [
        *(
            f"{name}=()"
            for name in (
                "accelerometer",
                "bluetooth",
                "camera",
                "display-capture",
                "encrypted-media",
                "geolocation",
                "gyroscope",
                "hid",
                "idle-detection",
                "magnetometer",
                "microphone",
                "midi",
                "payment",
                "picture-in-picture",
                "publickey-credentials-get",
                "screen-wake-lock",
                "serial",
                "usb",
                "xr-spatial-tracking",
            )
        ),
        "autoplay=(self)",
        "clipboard-write=(self)",
        "fullscreen=(self)",
    ]
)
# The most any request may send (a sentence of words, a list of bookmarks or
# settings is a few KB); 413 above it. Uploads say their own (backups,
# covers, pictures).
MAX_BODY = 1024 * 1024

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class PersonalCovers:
    """Shows each person the covers they chose: in the server's JSON answers,
    the cover of a book or comic they chose a picture for becomes that
    picture (services/pictures.py). Sign-in (auth.current_sign_in) leaves
    the person's choices in the request's state; answers for people with
    none pass straight through."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "GET" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        held: list[Message] = []

        async def send_covers(message: Message) -> None:
            if message["type"] == "http.response.start":
                kind = MutableHeaders(scope=message).get("content-type") or ""
                if state.get("chosen_pictures") and kind.startswith("application/json"):
                    held.append(message)
                    return
            elif held and message["type"] == "http.response.body":
                held.append(message)
                if message.get("more_body"):
                    return
                body = b"".join(m.get("body", b"") for m in held[1:])
                body = pictures_service.rewrite(body, state["chosen_pictures"])
                start = held[0]
                MutableHeaders(scope=start)["content-length"] = str(len(body))
                await send(start)
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        await self.app(scope, receive, send_covers)


# Answers not worth squeezing: books, comics, pictures and audio are packed
# already (Starlette's own list covers pictures, audio, video and zip files).
PACKED = (
    *DEFAULT_EXCLUDED_CONTENT_TYPES,
    "application/epub+zip",
    "application/pdf",
    "application/octet-stream",
    "application/x-mobipocket-ebook",
    "application/vnd.amazon.ebook",
    "application/vnd.comicbook+zip",
    "application/vnd.comicbook-rar",
    "application/x-cbz",
    "application/x-cbr",
)

# GET answers that are only the library (lists and pages of books, series,
# authors, collections and comics). Sign-in, accounts, devices, admin pages
# and logs are left out, so they stay unstored ("no-store").
LIBRARY_READS = (
    "/api/libraries",
    "/api/items/",
    "/api/all",
    "/api/browse",
    "/api/series/",
    "/api/authors/",
    "/api/collections",
    "/api/comics/",
    "/api/continue",
    "/api/search",
)


def _same_tag(asked: str, tag: str) -> bool:
    """Whether an If-None-Match header names this fingerprint (weak or not)."""
    bare = tag.removeprefix("W/")
    return any(t.strip().removeprefix("W/") in (bare, "*") for t in asked.split(","))


class Revalidate:
    """Gives the library's JSON answers a fingerprint (ETag) and lets phones
    and browsers keep them ("private, no-cache": kept on that device, but
    checked each time). An unchanged answer comes back as "Not modified"
    with no body, so a slow connection carries a few bytes instead of the
    whole list. Pictures, audio and books pass straight through."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "GET" or not scope["path"].startswith(LIBRARY_READS):
            await self.app(scope, receive, send)
            return
        asked = Headers(scope=scope).get("if-none-match", "")
        held: list[Message] = []

        async def fingerprint(message: Message) -> None:
            if message["type"] == "http.response.start":
                kind = MutableHeaders(scope=message).get("content-type") or ""
                if message["status"] == 200 and kind.startswith("application/json"):
                    held.append(message)
                    return
            elif held and message["type"] == "http.response.body":
                held.append(message)
                if message.get("more_body"):
                    return
                body = b"".join(m.get("body", b"") for m in held[1:])
                start = held[0]
                headers = MutableHeaders(scope=start)
                tag = 'W/"' + hashlib.blake2b(body, digest_size=12).hexdigest() + '"'
                headers["etag"] = tag
                if "cache-control" not in headers:
                    headers["cache-control"] = "private, no-cache"
                if asked and _same_tag(asked, tag):
                    start["status"] = 304
                    for name in ("content-length", "content-type"):
                        if name in headers:
                            del headers[name]
                    body = b""
                await send(start)
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        await self.app(scope, receive, fingerprint)


class SecurityHeaders:
    """Adds safe defaults to every answer, and turns away changes another
    site's page sends with someone's cookie. A plain ASGI middleware, so
    audio passing through keeps streaming and stops when the listener goes away."""

    DEFAULTS = (
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "same-origin"),
        ("Cross-Origin-Opener-Policy", "same-origin"),
        # Everything a page uses comes from this server (the reader's pages are
        # blob: frames of the same origin), so pages refuse other sites' files
        # and other sites can't load Bookend's covers, files or audio.
        ("Cross-Origin-Embedder-Policy", "require-corp"),
        ("Cross-Origin-Resource-Policy", "same-origin"),
        ("Permissions-Policy", PERMISSIONS_POLICY),
    )

    def __init__(self, app: ASGIApp):
        self.app = app

    @staticmethod
    def _cross_site_change(scope: Scope) -> bool:
        """A change sent by a page of another site (another address under
        the same parent domain counts) using the browser's cookie. Phones send their key in
        a header and browsers' own requests say same-origin, so neither is
        caught. Only a Bearer key counts as the phone's: a browser adds
        Basic login details for a password-protected proxy by itself."""
        if scope["method"] not in UNSAFE_METHODS:
            return False
        site = authorization = None
        for name, value in scope["headers"]:
            if name == b"sec-fetch-site":
                site = value.decode("latin-1")
            elif name == b"authorization":
                authorization = value
        phone = authorization is not None and authorization[:7].lower() == b"bearer "
        return not phone and site in ("cross-site", "same-site")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        api = scope["path"].startswith("/api/")
        https = scope.get("scheme") == "https"

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in self.DEFAULTS:
                    headers.setdefault(name, value)
                headers.setdefault("Content-Security-Policy", API_POLICY if api else PAGE_POLICY)
                if https:
                    headers.setdefault("Strict-Transport-Security", "max-age=31536000")
                if api:
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        if self._cross_site_change(scope):
            refused = JSONResponse(
                {"detail": words.tr("That came from another site, so Bookend turned it down.")}, 403
            )
            await refused(scope, receive, send_with_headers)
            return
        await self.app(scope, receive, send_with_headers)


def create_app(
    *,
    abs_transport: httpx.BaseTransport | None = None,
    kavita_transport: httpx.BaseTransport | None = None,
    web_transport: httpx.BaseTransport | None = None,
    bindarr_transport: httpx.BaseTransport | None = None,
    github_transport: httpx.BaseTransport | None = None,
    navidrome_transport: httpx.BaseTransport | None = None,
    abs_socket: abs_socket_.Connect | None = None,
    match_pause: float = matcher_.PAUSE,
) -> FastAPI:
    """``abs_transport`` and ``kavita_transport`` replace the network on the
    way to Audiobookshelf and Kavita, ``web_transport`` on the way to
    Audible's cover pictures, and ``abs_socket`` opens Audiobookshelf's live
    connection (tests use fake ones), and ``bindarr_transport`` reaches
    Bindarr's lists, and ``github_transport`` asks GitHub for the latest
    release (the daily new-version check). ``match_pause`` is the wait between
    books when matching."""
    # The server shows no API docs pages. docs/openapi.json describes the routes other
    # apps may use (bookend/openapi.py; scripts/export_openapi.py writes it).
    app = FastAPI(
        title="Bookend",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        # Bodies are read before anyone is checked: none bigger than this,
        # apart from the three uploads, which set their own (MAX_BODY).
        max_body_size=MAX_BODY,
    )
    # Set when the database can't be used (bookend/blocked.py, see lifespan).
    app.state.blocked = None
    app.state.login_throttle = LoginThrottle()
    # The open health check's answer, kept a few seconds (services/status.py).
    app.state.health = status_.Health()
    # When each device last checked its person with Audiobookshelf (auth.recheck).
    app.state.abs_checks = {}
    # Phones' one-time passes into the web pages (api/auth.page_pass).
    app.state.page_passes = {}
    # TVs waiting to be linked with a short code (api/tv).
    app.state.tv_links = TvLinks()
    # Send to Kindle: how many books each person sent in the last hour.
    app.state.kindle_limit = kindle_.SendLimit()
    app.state.abs_transport = abs_transport
    app.state.kavita_transport = kavita_transport
    app.state.web_transport = web_transport
    app.state.bindarr_transport = bindarr_transport
    app.state.github_transport = github_transport
    app.state.navidrome_transport = navidrome_transport
    # The daily backup and new-version check (services/chores.py).
    app.state.chores = chores_.Chores(
        github_transport=github_transport, abs_transport=abs_transport, kavita_transport=kavita_transport
    )
    # Automatic collections and matching, started and stopped with Bookend
    # (see lifespan). New books the matcher hears of refresh the collections.
    app.state.collector = collector_.Collector(
        abs_transport=abs_transport, bindarr_transport=bindarr_transport
    )
    app.state.matcher = matcher_.Matcher(
        abs_transport=abs_transport,
        connect=abs_socket,
        pause=match_pause,
        on_new_books=app.state.collector.poke,
    )

    # Innermost first: chosen covers go in, then the fingerprint is taken of
    # what the person gets, then the safe headers, and last the squeezing
    # (gzip) of lists and the web app's code for slow connections.
    # Innermost of all: while the database can't be used, every request gets
    # the page that says why (bookend/blocked.py) and nothing else runs.
    app.add_middleware(blocked_.BlockedPages)
    app.add_middleware(PersonalCovers)
    app.add_middleware(Revalidate)
    app.add_middleware(SecurityHeaders)
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6, exclude_content_types=PACKED)
    # The language the website or app asked for (Accept-Language), for the
    # server's own words (bookend/words.py).
    app.add_middleware(words.RequestLanguage)
    # Outermost: a URL base (BOOKEND_URL_BASE) comes off before anything else
    # looks at the path (bookend/urlbase.py).
    app.add_middleware(UrlBase, base=settings.url_base)

    for module in API_MODULES:
        app.include_router(module.router, prefix="/api")

    # Before the web app's catch-all, and there even without a built web app.
    add_privacy_page(app)
    add_api_docs(app)
    _mount_web_ui(app)
    return app


# The ebook reader's modules (foliate-js, pdf.js) end in .mjs; browsers only
# run modules sent as JavaScript, and slim images may not know the type.
mimetypes.add_type("text/javascript", ".mjs")
# And plain .js (look.js), whatever the computer's own list says.
mimetypes.add_type("text/javascript", ".js")
# The home-screen manifest (name and icons when added to a phone's home screen).
mimetypes.add_type("application/manifest+json", ".webmanifest")


class BuiltFiles(StaticFiles):
    """The web app's built code (assets/): each file's name carries a
    fingerprint of what's in it, so browsers keep it for a year without
    asking again; a new version comes with new names."""

    def file_response(self, *args, **kwargs) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


# The page itself is checked every time, so a new version shows at once (an
# unchanged one costs a "Not modified"); icons and the reader's modules
# (foliate/) are kept an hour, then checked.
PAGE_CACHE = "no-cache"
FILE_CACHE = "public, max-age=3600"


def _file(request: Request, path: Path, keep: str) -> Response:
    # Reviewed (CodeQL path-injection): _file is only given index.html or a file web_ui has
    # resolved and found inside the built website's folder (below).
    # codeql[py/path-injection]
    response = FileResponse(path, stat_result=path.stat(), headers={"Cache-Control": keep})
    asked = request.headers.get("if-none-match")
    if asked and _same_tag(asked, response.headers["etag"]):
        return Response(status_code=304, headers={"ETag": response.headers["etag"], "Cache-Control": keep})
    return response


# The web app's page names its base in <base href="/">; under a URL base it
# says /bookend/ instead, so its files, links and router all start there
# (frontend/src/base.js reads it).
ROOT_BASE = '<base href="/">'


def _page(request: Request, index: Path) -> Response:
    """The web app's page, with the URL base in it when there is one."""
    base = settings.url_base
    if not base:
        return _file(request, index, PAGE_CACHE)
    html = index.read_text(encoding="utf-8")
    ours = f'<base href="{base}/">'
    html = (
        html.replace(ROOT_BASE, ours, 1)
        if ROOT_BASE in html
        else html.replace("<head>", f"<head>\n    {ours}", 1)
    )
    body = html.encode()
    tag = '"' + hashlib.blake2b(body, digest_size=12).hexdigest() + '"'
    headers = {"Cache-Control": PAGE_CACHE, "ETag": tag}
    asked = request.headers.get("if-none-match")
    if asked and _same_tag(asked, tag):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="text/html; charset=utf-8", headers=headers)


def _mount_web_ui(app: FastAPI) -> None:
    """Serve the built React app, with every non-API path falling back to
    index.html so the browser's router handles it."""
    index = STATIC_DIR / "index.html"
    if not index.is_file():
        return
    assets = STATIC_DIR / "assets"
    if assets.is_dir():
        app.mount("/assets", BuiltFiles(directory=assets), name="assets")
    root = STATIC_DIR.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def web_ui(path: str, request: Request) -> Response:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail=words.tr("Not found"))
        if path:
            # Reviewed (CodeQL path-injection): the asked-for path is resolved, then used only when it's
            # a file inside the built website's folder (root in its parents) and not index.html itself.
            # Anything else gets the page, as any unknown address does.
            # codeql[py/path-injection]
            candidate = (STATIC_DIR / path).resolve()
            # codeql[py/path-injection]
            if candidate.is_file() and root in candidate.parents and candidate != index.resolve():
                return _file(request, candidate, FILE_CACHE)
        return _page(request, index)


def run() -> None:
    parser = argparse.ArgumentParser(prog="bookend", description="Bookend server")
    parser.parse_args()
    console_format = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    logging.basicConfig(level=settings.log_level.upper(), format=console_format)
    # The container's log shows what the Logs page shows: secrets blanked out.
    for handler in logging.getLogger().handlers:
        handler.setFormatter(logbuffer.RedactingFormatter(console_format))
    # httpx lists every address it calls at INFO, and Kavita's picture
    # addresses carry its key.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    serve()


def serve() -> None:
    """Serve until Restart, Shut down or `docker stop`; after Restart, start
    Bookend again."""
    import uvicorn

    config = uvicorn.Config(
        create_app(),
        host=settings.host,
        port=settings.port,
        proxy_headers=True,
        forwarded_allow_ips=settings.trusted_proxies,
        log_level=settings.log_level.lower(),
        # On stopping, requests under way get this long to finish: an audio
        # stream would otherwise hold a restart up until it ends. Under
        # Docker's own 10 seconds before it kills the process.
        timeout_graceful_shutdown=8,
    )
    server = uvicorn.Server(config)
    # Restart and Shut down (the account menu) stop this server.
    stopping.attach(server)
    server.run()
    if not server.started:
        sys.exit(3)  # as uvicorn.run does when it couldn't start
    if stopping.start_again():
        start_again()


# The command main.run starts again with: this same Python, running Bookend
# (-P: nothing is loaded from the folder it runs in).
AGAIN = ["-P", "-c", "from bookend.main import run; run()"]


def start_again(execv=os.execv) -> None:
    """Start Bookend again in this same process, once everything has stopped
    (the web server, the chores, the matcher), so its container keeps running
    whatever its restart setting."""
    log.warning("Bookend is starting again")
    engine.dispose()
    logging.shutdown()
    execv(sys.executable, [sys.executable, *AGAIN])


if __name__ == "__main__":
    run()
