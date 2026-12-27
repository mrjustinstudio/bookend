"""The description of Bookend's API for other apps: docs/openapi.json.

Only the routes in PUBLIC are described, with the words written here (not the
code's docstrings, which are for whoever works on Bookend). Admin routes and
the helpers behind Bookend's own pages are left out on purpose and may change
without notice.

scripts/export_openapi.py writes the file, and tests/test_openapi.py fails
when it is out of date, so a change to a listed route also changes the file.
"""

from __future__ import annotations

import json
import warnings
from typing import Any, NamedTuple

from fastapi import FastAPI
from fastapi.routing import APIRoute

from . import auth
from .api.comics import comics_reader

ABOUT = """\
Bookend's API, for apps that play and read from a Bookend server. Every path
starts with `/api`, and requests and answers are JSON unless a route says
otherwise (audio, ebooks, comic pages and pictures come back as files).

## Signing in

People sign in with their **Audiobookshelf** user name and password; Bookend
has no accounts of its own.

1. Send `POST /api/auth/login` with `username`, `password`, a `device` name
   (shown to the person under Your devices) and `"want_token": true`.
2. The answer has `token`. Send it on every request as
   `Authorization: Bearer <token>`.
3. Keep the token in the device's secure storage. It lasts until the person
   signs that device out, changes their password, or doesn't use it for the
   server's idle limit (30 days unless the owner changed it).

Browsers get the same sign-in as the `bookend_session` cookie instead, so they
send no header. Devices without a keyboard can sign in with a code the person
types on another device: see `POST /api/auth/tv/start`.

## Errors

Errors come back as `{"detail": "A sentence to show the person."}`.

- `401`: not signed in, or the sign-in has ended. Sign in again.
- `403`: this person isn't allowed to do that.
- `429`: too many tries (for example wrong passwords). Wait for the number of
  seconds in the `Retry-After` header.
- `502`: Bookend couldn't reach Audiobookshelf or Kavita.
"""

BEARER = "bearerAuth"
COOKIE = "cookieAuth"
SIGNED_IN = [{BEARER: []}, {COOKIE: []}]
# Open to everyone, but they use the sign-in when there is one.
SIGN_IN_IF_ANY = {("get", "/api/auth/status"), ("post", "/api/auth/logout")}

TAGS = [
    ("Sign-in", "Signing in and out, devices and passwords."),
    ("Library", "Libraries, books, series and authors."),
    ("Listening", "Playing audiobooks and saving the place."),
    ("Reading", "Ebooks, the place in them, and Send to Kindle."),
    ("Comics", "Comics from Kavita. Each needs the person's Can read comics permission."),
    ("Collections", "The person's own collections, shared collections and comic collections."),
    ("Settings", "The person's player and reader settings, saved with their account."),
    ("Reports", "Reporting a problem with a book."),
    ("System", "Health and version."),
]


class Doc(NamedTuple):
    tag: str
    op: str  # operationId, for apps that make code from the file
    summary: str
    more: str = ""


PUBLIC: dict[tuple[str, str], Doc] = {
    # --- Sign-in ---
    ("get", "/api/auth/status"): Doc(
        "Sign-in",
        "getSignInStatus",
        "Who is signed in",
        "Open to everyone. `user` is the signed-in person, or `null`.",
    ),
    ("post", "/api/auth/login"): Doc(
        "Sign-in",
        "signIn",
        "Sign in",
        "With an Audiobookshelf user name and password. Apps pass `device` and"
        ' `"want_token": true` and get `token` back; browsers get a cookie.'
        " Wrong passwords are limited (see Errors).",
    ),
    ("post", "/api/auth/logout"): Doc(
        "Sign-in",
        "signOut",
        "Sign out",
        "Ends this device's sign-in. The token stops working.",
    ),
    ("get", "/api/auth/me"): Doc(
        "Sign-in",
        "getMe",
        "The signed-in person",
        "Checks with Audiobookshelf that the sign-in still works, and returns the person"
        " with what they're allowed to do.",
    ),
    ("post", "/api/auth/password"): Doc(
        "Sign-in",
        "changePassword",
        "Change your password",
        "Changes the person's Audiobookshelf password. Their other devices are signed out.",
    ),
    ("get", "/api/auth/devices"): Doc(
        "Sign-in",
        "listDevices",
        "Your devices",
        "The browsers, phones and TVs signed in as this person.",
    ),
    ("post", "/api/auth/devices/{device_id}/sign-out"): Doc(
        "Sign-in",
        "signOutDevice",
        "Sign a device out",
        "Signs one of the person's devices out.",
    ),
    ("post", "/api/auth/tv/start"): Doc(
        "Sign-in",
        "startCodeSignIn",
        "Start signing in with a code",
        "For devices without a keyboard. Open to everyone. Show the person `code`; they type it"
        " on a signed-in device (`POST /api/auth/tv/link`). Keep `secret` to yourself and send"
        " it to `POST /api/auth/tv/poll` every `interval` seconds. The code lasts"
        " `expires_in` seconds and works once.",
    ),
    ("post", "/api/auth/tv/poll"): Doc(
        "Sign-in",
        "pollCodeSignIn",
        "Check whether the code was typed",
        'Open to everyone. `{"state": "waiting"}` until the code is typed, then'
        ' `{"state": "linked", "token": ..., "user": ...}` once. 410 when the code has run out:'
        " start again for a new one.",
    ),
    ("post", "/api/auth/tv/link"): Doc(
        "Sign-in",
        "linkCodeSignIn",
        "Type a code to sign a device in",
        "On the device that's already signed in: the code the other device shows, and the"
        " person's password. Signs that device in as this person.",
    ),
    ("post", "/api/me/delete"): Doc(
        "Sign-in",
        "deleteMyAccount",
        "Delete your account",
        "Deletes the person's account in Bookend and in Audiobookshelf, with their progress,"
        " bookmarks and settings, after their password. It can't be undone. The books stay.",
    ),
    # --- System ---
    ("get", "/api/system/health"): Doc(
        "System",
        "getHealth",
        "Health check",
        "Open to everyone. 200 while Bookend is running.",
    ),
    ("get", "/api/system/status"): Doc(
        "System",
        "getStatus",
        "Version and connections",
        "Bookend's version, and whether Audiobookshelf answers.",
    ),
    # --- Library ---
    ("get", "/api/libraries"): Doc(
        "Library", "listLibraries", "Your libraries", "The libraries this person can see."
    ),
    ("get", "/api/libraries/{library_id}/shelves"): Doc(
        "Library",
        "getShelves",
        "Home shelves",
        "A library's home rows, such as continue listening, continue reading and recently added.",
    ),
    ("get", "/api/libraries/{library_id}/items"): Doc(
        "Library",
        "listLibraryItems",
        "Books in a library",
        "One page of a library's books, sorted and filtered.",
    ),
    ("get", "/api/libraries/{library_id}/search"): Doc(
        "Library",
        "searchLibrary",
        "Search a library",
        "Books, series and authors matching the words.",
    ),
    ("get", "/api/libraries/{library_id}/series/{series_id}"): Doc(
        "Library",
        "getSeries",
        "A series",
        "A series and its books in order.",
    ),
    ("get", "/api/all"): Doc(
        "Library",
        "listAllBooks",
        "Every book",
        "Every book in every library the person can see, one card per book even when it's both"
        " an audiobook and an ebook.",
    ),
    ("get", "/api/browse"): Doc(
        "Library",
        "browseBooks",
        "Books sharing a detail",
        "Every book with one detail in common, such as a narrator, publisher, genre or tag.",
    ),
    ("get", "/api/items/{item_id}"): Doc(
        "Library",
        "getBook",
        "A book",
        "A book with its details, files, chapters and the person's progress.",
    ),
    ("get", "/api/items/{item_id}/related"): Doc(
        "Library",
        "getRelatedBooks",
        "More like this book",
        "More in the book's series and more by its authors.",
    ),
    ("get", "/api/items/{item_id}/versions"): Doc(
        "Library",
        "listBookVersions",
        "Copies of a book",
        "The copies of this book in the library (itself included), such as the audiobook and the"
        " ebook, and which one the person uses.",
    ),
    ("put", "/api/items/{item_id}/version"): Doc(
        "Library",
        "chooseBookVersion",
        "Use this copy",
        "Remembers this copy as the one the person uses.",
    ),
    ("get", "/api/items/{item_id}/cover"): Doc(
        "Library",
        "getBookCover",
        "A book's cover",
        "A picture. `width` asks for a smaller one. The person's own cover, if they chose one.",
    ),
    ("post", "/api/items/{item_id}/finished"): Doc(
        "Library",
        "markBookFinished",
        "Mark finished or not",
        "Marks the book finished, or not finished, for this person.",
    ),
    ("get", "/api/authors/{author_id}"): Doc(
        "Library", "getAuthor", "An author", "An author and their books."
    ),
    ("get", "/api/authors/{author_id}/image"): Doc(
        "Library", "getAuthorImage", "An author's picture", "A picture."
    ),
    # --- Listening ---
    ("post", "/api/items/{item_id}/play"): Doc(
        "Listening",
        "startListening",
        "Start listening",
        "Starts a listening session. The answer has `session_id`, `start_time` (seconds into the"
        " book), `speed`, `duration`, `chapters` and `tracks` (the audio to play). Say which"
        " audio types the app can play in `mime_types`, and whether it plays HLS.",
    ),
    ("post", "/api/play/{session_id}/save"): Doc(
        "Listening",
        "saveListeningPlace",
        "Save the place",
        "Send every few seconds while playing. `open` is false when the session has ended: start a new one.",
    ),
    ("post", "/api/play/{session_id}/close"): Doc(
        "Listening",
        "stopListening",
        "Stop listening",
        "Saves the place one last time and ends the session.",
    ),
    ("get", "/api/play/{session_id}/place"): Doc(
        "Listening",
        "checkListeningPlace",
        "Has another device moved on?",
        "`moved` is true when another device saved a newer place since this session last"
        " saved; `progress` has it.",
    ),
    ("get", "/api/items/{item_id}/audio/{file_id}"): Doc(
        "Listening",
        "getAudioFile",
        "An audio file",
        "One of the book's audio files. Supports range requests.",
    ),
    ("get", "/api/play/{session_id}/stream/{name}"): Doc(
        "Listening",
        "getStreamPart",
        "A piece of a converted stream",
        "For sessions where the audio is converted as it plays (HLS): the playlist and its pieces.",
    ),
    ("get", "/api/items/{item_id}/saving"): Doc(
        "Listening",
        "getFilesForSaving",
        "Files to save for offline",
        "The audio files to save a book on the device. Needs the person's permission to save books.",
    ),
    ("post", "/api/items/{item_id}/place"): Doc(
        "Listening",
        "saveOfflinePlace",
        "Save a place reached offline",
        "Sends a place reached with no connection, with when it was reached. `saved` is false"
        " when another device has a newer place; `progress` then has it.",
    ),
    ("put", "/api/items/{item_id}/speed"): Doc(
        "Listening",
        "saveBookSpeed",
        "Remember a book's speed",
        "The playing speed to remember for this book.",
    ),
    # --- Reading ---
    ("get", "/api/items/{item_id}/ebook"): Doc(
        "Reading",
        "getEbookFile",
        "The ebook file",
        "The book's ebook file (EPUB, MOBI, AZW3 or PDF).",
    ),
    ("post", "/api/items/{item_id}/send-to-kindle"): Doc(
        "Reading",
        "sendToKindle",
        "Email the ebook to the person's Kindle",
        "Sends the book's EPUB or PDF (up to 50 MB) to the Kindle address saved on the person's account,"
        " from the server's mail account. Needs Can save books to their phone. 409 when the server has no"
        " mail account or the person has no Kindle address; 422 when the book can't go to Kindle; 429"
        " (with Retry-After) after 20 sends in an hour; 502 when the mail server turns it down.",
    ),
    ("get", "/api/me/kindle"): Doc(
        "Reading",
        "getKindle",
        "The person's Send to Kindle setup",
        "Their Kindle address, whether the server can send, the address books come from (to approve on"
        " Amazon), and the formats and size Kindle takes.",
    ),
    ("put", "/api/me/kindle"): Doc(
        "Reading",
        "saveKindleAddress",
        "Save the person's Kindle address",
        "An address ending in @kindle.com or @free.kindle.com; an empty `address` removes it.",
    ),
    ("get", "/api/items/{item_id}/reading"): Doc(
        "Reading",
        "getReadingPlace",
        "Where the person is in the ebook",
        "The saved place, or none.",
    ),
    ("put", "/api/items/{item_id}/reading"): Doc(
        "Reading",
        "saveReadingPlace",
        "Save the place in the ebook",
        "`location` is the reader's own place marker (such as an EPUB CFI) and `fraction` how far"
        " through the book, from 0 to 1.",
    ),
    # --- Comics ---
    ("get", "/api/comics/libraries"): Doc(
        "Comics", "listComicLibraries", "Comic libraries", "Kavita's libraries."
    ),
    ("get", "/api/comics/libraries/{library_id}/series"): Doc(
        "Comics",
        "listComicSeries",
        "Series in a comic library",
        "One page of a library's series.",
    ),
    ("get", "/api/comics/search"): Doc(
        "Comics", "searchComics", "Search comics", "Series matching the words."
    ),
    ("get", "/api/comics/continue"): Doc(
        "Comics",
        "continueComics",
        "Comics to continue",
        "Comics the person is part-way through.",
    ),
    ("get", "/api/comics/series/{series_id}"): Doc(
        "Comics",
        "getComicSeries",
        "A comic series",
        "A series with its volumes and issues.",
    ),
    ("get", "/api/comics/chapters/{chapter_id}"): Doc(
        "Comics",
        "getComicIssue",
        "An issue",
        "An issue (or chapter) with its page count and the person's place.",
    ),
    ("put", "/api/comics/chapters/{chapter_id}/place"): Doc(
        "Comics",
        "saveComicPlace",
        "Save the place in an issue",
        "The page reached, and whether it's finished.",
    ),
    ("get", "/api/comics/chapters/{chapter_id}/pages/{page}"): Doc(
        "Comics",
        "getComicPage",
        "A page",
        "One page as a picture. 0 is the first page.",
    ),
    ("get", "/api/comics/series/{series_id}/cover"): Doc(
        "Comics", "getComicSeriesCover", "A series' cover", "A picture."
    ),
    ("get", "/api/comics/chapters/{chapter_id}/cover"): Doc(
        "Comics",
        "getComicIssueCover",
        "An issue's cover",
        "A picture.",
    ),
    # --- Collections ---
    ("get", "/api/collections"): Doc(
        "Collections",
        "listCollections",
        "Collections",
        "The shared collections and the person's own, each with its cover books.",
    ),
    ("get", "/api/collections/shared/{cid}"): Doc(
        "Collections",
        "getSharedCollection",
        "A shared collection",
        "A shared collection and its books.",
    ),
    ("get", "/api/collections/mine/{cid}"): Doc(
        "Collections",
        "getMyCollection",
        "One of your collections",
        "One of the person's collections and its books.",
    ),
    ("get", "/api/items/{item_id}/collections"): Doc(
        "Collections",
        "getBookCollections",
        "Collections a book is in",
        "Which of the person's collections hold this book.",
    ),
    ("post", "/api/collections/mine"): Doc(
        "Collections",
        "createMyCollection",
        "Make a collection",
        "A new collection only this person sees, optionally with books in it.",
    ),
    ("patch", "/api/collections/mine/{cid}"): Doc(
        "Collections",
        "changeMyCollection",
        "Change a collection",
        "Rename it, change its description, or reorder it.",
    ),
    ("post", "/api/collections/mine/{cid}/items"): Doc(
        "Collections",
        "addToMyCollection",
        "Add a book or comic",
        "Adds a book, or a comic with `source` set, to the end.",
    ),
    ("delete", "/api/collections/mine/{cid}/items/{source}/{item_id}"): Doc(
        "Collections",
        "removeFromMyCollection",
        "Take a book out",
        "Takes a book or comic out of the collection.",
    ),
    ("delete", "/api/collections/mine/{cid}"): Doc(
        "Collections",
        "deleteMyCollection",
        "Delete a collection",
        "Deletes one of the person's collections. The books stay.",
    ),
    ("get", "/api/comics/collections"): Doc(
        "Collections", "listComicCollections", "Comic collections", "Kavita's collections."
    ),
    ("get", "/api/comics/collections/{cid}"): Doc(
        "Collections",
        "getComicCollection",
        "A comic collection",
        "A Kavita collection and its series.",
    ),
    ("get", "/api/comics/collections/{cid}/cover"): Doc(
        "Collections",
        "getComicCollectionCover",
        "A comic collection's cover",
        "A picture.",
    ),
    # --- Settings ---
    ("get", "/api/me/settings"): Doc(
        "Settings",
        "getSettings",
        "Your settings",
        "The person's player and reader settings, with the defaults filled in.",
    ),
    ("patch", "/api/me/settings"): Doc(
        "Settings",
        "changeSettings",
        "Change settings",
        "Changes only the settings sent.",
    ),
    ("delete", "/api/me/settings"): Doc(
        "Settings",
        "resetSettings",
        "Back to the defaults",
        "One group (`player` or `reader`), or all of them.",
    ),
    # --- Reports ---
    ("post", "/api/items/{item_id}/reports"): Doc(
        "Reports",
        "reportProblem",
        "Report a problem",
        "A problem with a book for the server's admins: `missing_cover`, `wrong_cover`,"
        " `wrong_details` or `other`, with an optional note.",
    ),
    ("get", "/api/items/{item_id}/reports"): Doc(
        "Reports",
        "listMyReports",
        "Your reports about a book",
        "This person's reports about the book, newest first.",
    ),
}

ERROR_SCHEMA = {
    "title": "Error",
    "type": "object",
    "properties": {"detail": {"type": "string", "title": "A sentence to show the person"}},
    "required": ["detail"],
}


def _api_routes() -> list[APIRoute]:
    """Every route under /api, from the same routers create_app() adds."""
    from .main import API_MODULES

    found = []
    for module in API_MODULES:
        for route in module.router.routes:
            if isinstance(route, APIRoute):
                found.append(route)
    return found


def _needs(dependant) -> set[str]:
    """What a route asks of the caller, from its dependencies (and theirs)."""
    out: set[str] = set()
    for dep in dependant.dependencies:
        if dep.call is auth.require_admin:
            out.add("admin")
        elif dep.call in (auth.current_sign_in, auth.current_account):
            out.add("signed-in")
        elif dep.call is comics_reader:
            out.update({"signed-in", "comics"})
        out |= _needs(dep)
    return out


def who_may_call() -> dict[tuple[str, str], set[str]]:
    """(method, path) of every API route -> what it asks of the caller."""
    out: dict[tuple[str, str], set[str]] = {}
    for route in _api_routes():
        for method in route.methods:
            out[(method.lower(), "/api" + route.path)] = _needs(route.dependant)
    return out


def _refs(node: Any, found: set[str]) -> None:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            found.add(ref.rsplit("/", 1)[1])
        for value in node.values():
            _refs(value, found)
    elif isinstance(node, list):
        for value in node:
            _refs(value, found)


def public_spec(app: FastAPI) -> dict:
    """The OpenAPI document for the routes in PUBLIC, from the app's own."""
    with warnings.catch_warnings():
        # The TV films route answers GET and HEAD under one name; it isn't public.
        warnings.simplefilter("ignore", UserWarning)
        full = app.openapi()
    needs = who_may_call()

    paths: dict[str, dict] = {}
    for (method, path), doc in PUBLIC.items():
        op = full["paths"].get(path, {}).get(method)
        if op is None:
            raise LookupError(f"{method.upper()} {path} is in PUBLIC but the app has no such route")
        need = needs[(method, path)]
        if "admin" in need:
            raise ValueError(f"{method.upper()} {path} is for admins and can't be public")
        more = doc.more
        if "comics" in need:
            more += " Needs the person's Can read comics permission (403 without it)."
        if need:
            security = SIGNED_IN
        elif (method, path) in SIGN_IN_IF_ANY:
            security = [{}, *SIGNED_IN]
        else:
            security = []
        responses = {code: _untitled(answer) for code, answer in op.get("responses", {}).items()}
        if need:
            responses.setdefault("401", _error("Not signed in, or the sign-in has ended."))
        if "comics" in need:
            responses.setdefault("403", _error("Comics aren't turned on for this person."))
        described = {
            "tags": [doc.tag],
            "summary": doc.summary,
            "description": more.strip(),
            "operationId": doc.op,
            "security": security,
        }
        for key in ("parameters", "requestBody"):
            if key in op:
                described[key] = op[key]
        described["responses"] = dict(sorted(responses.items()))
        paths.setdefault(path, {})[method] = described

    schemas = full.get("components", {}).get("schemas", {})
    if "Error" in schemas:
        raise ValueError("A model is called Error, the name the error answers use")
    schemas = {**schemas, "Error": ERROR_SCHEMA}
    keep: set[str] = set()
    _refs(paths, keep)
    while True:  # schemas can point at other schemas
        more_refs: set[str] = set()
        _refs({name: schemas[name] for name in keep}, more_refs)
        if more_refs <= keep:
            break
        keep |= more_refs
    clashes = sorted(name for name in keep if "__" in name)
    if clashes:  # two models share a name, so FastAPI named them after their modules
        raise ValueError(f"Give these models names of their own: {', '.join(clashes)}")
    kept = {name: schemas[name] for name in sorted(keep)}

    return {
        "openapi": full["openapi"],
        "info": {
            "title": "Bookend API",
            "version": full["info"]["version"],
            "description": ABOUT,
        },
        "servers": [{"url": "http://localhost:7990", "description": "Your Bookend server"}],
        "tags": [{"name": name, "description": text} for name, text in TAGS],
        "paths": dict(sorted(paths.items())),
        "components": {
            "schemas": kept,
            "securitySchemes": {
                BEARER: {
                    "type": "http",
                    "scheme": "bearer",
                    "description": "The `token` from signing in with `want_token`, for apps.",
                },
                COOKIE: {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "bookend_session",
                    "description": "Set by signing in from a browser.",
                },
            },
        },
    }


def _untitled(answer: dict) -> dict:
    """Drop the titles FastAPI makes up for untyped answers ("Response Login Api Auth
    Login Post"): they name the code, not anything an app needs."""
    answer = dict(answer)
    content = {}
    for kind, body in answer.get("content", {}).items():
        schema = body.get("schema", {})
        if str(schema.get("title", "")).startswith("Response "):
            schema = {k: v for k, v in schema.items() if k != "title"}
        content[kind] = {**body, "schema": schema}
    if content:
        answer["content"] = content
    return answer


def _error(text: str) -> dict:
    return {
        "description": text,
        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}},
    }


def render(spec: dict) -> str:
    """The file's text: stable, so a change shows as a small diff."""
    return json.dumps(spec, indent=2, ensure_ascii=False) + "\n"
