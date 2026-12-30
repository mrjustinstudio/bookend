"""A Bookend with made-up books, for screenshots and for trying the website.

It runs the real server against the tests' stand-in Audiobookshelf
(backend/tests/fake_abs.py) with an invented library and drawn covers, in a
temporary data folder. Nothing leaves this computer, and nothing is kept.

    cd backend
    pip install -e '.[dev]'
    python ../scripts/demo_server.py            # then open http://127.0.0.1:7991

Sign in as "Robin" with the password "root password 1" (an Audiobookshelf root
user in the stand-in). Comics come from the tests' stand-in Kavita, with drawn
pages (every seventh one wide, like a spread), so the comic reader works.
Music comes from the tests' stand-in Navidrome, and podcasts from the stand-in
Audiobookshelf. Every audiobook, episode and song plays the same three minutes
of silence, so the player works too; ebooks other than the checks' trap book
have no file. Build the website first (cd frontend && npm run build).
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import wave
import zipfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))
os.environ["BOOKEND_DATA_DIR"] = tempfile.mkdtemp(prefix="bookend-demo-")
os.environ["BOOKEND_ABS_URL"] = "http://abs.demo"
os.environ.setdefault("BOOKEND_PORT", "7991")

import httpx  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from tests.fake_abs import FakeAbs  # noqa: E402
from tests.fake_kavita import KEY as KAVITA_KEY  # noqa: E402
from tests.fake_kavita import FakeKavita  # noqa: E402
from tests.fake_library import AUDIO, EBOOKS, _book  # noqa: E402
from tests.fake_navidrome import PASSWORD as MUSIC_PASSWORD  # noqa: E402
from tests.fake_navidrome import URL as MUSIC_URL  # noqa: E402
from tests.fake_navidrome import USER as MUSIC_USER  # noqa: E402
from tests.fake_navidrome import FakeNavidrome  # noqa: E402

DAY = 86_400_000
NOW = 1_766_800_000_000

ORCHARD = {"id": "series-orchard", "name": "Orchard Tales"}
LANTERN = {"id": "series-lantern", "name": "The Lantern Cycle"}

# Every title, name, narrator and publisher here is invented.
# (id, library, title, author, narrator, hours, ebook format, series, cover colours)
BOOKS = [
    (
        "demo-1",
        AUDIO,
        "The Clockmaker's Orchard",
        "Mara Ellison",
        "Dev Castellan",
        11.5,
        None,
        (ORCHARD, "1"),
        ("#2f4858", "#f6ae2d"),
    ),
    (
        "demo-2",
        AUDIO,
        "Saltwater Letters",
        "Tobias Venn",
        "Iris Albrecht",
        8.2,
        None,
        None,
        ("#1b3b6f", "#9fd8cb"),
    ),
    (
        "demo-3",
        AUDIO,
        "A Map of Quiet Places",
        "Ines Calloway",
        "Sam Oduya",
        9.7,
        None,
        None,
        ("#4a314d", "#e8c547"),
    ),
    (
        "demo-4",
        AUDIO,
        "The Ninth Lantern",
        "Rowan Ashby",
        "Lena Brook",
        14.1,
        None,
        (LANTERN, "1"),
        ("#3d0c11", "#ff9f1c"),
    ),
    (
        "demo-5",
        AUDIO,
        "Lantern of the Deep",
        "Rowan Ashby",
        "Lena Brook",
        15.3,
        None,
        (LANTERN, "2"),
        ("#0b3954", "#ff9f1c"),
    ),
    (
        "demo-6",
        AUDIO,
        "Under the Copper Moon",
        "Priya Halden",
        "Theo Marsh",
        7.4,
        None,
        None,
        ("#5f0f40", "#fb8b24"),
    ),
    (
        "demo-7",
        AUDIO,
        "The Weather Archive",
        "Felix Morrow",
        "Ana Quill",
        10.9,
        None,
        None,
        ("#264653", "#e9c46a"),
    ),
    (
        "demo-8",
        AUDIO,
        "Small Hours at the Station",
        "June Okafor",
        "Marcus Hale",
        6.6,
        None,
        None,
        ("#22223b", "#c9ada7"),
    ),
    (
        "demo-9",
        EBOOKS,
        "Notes from the Glasshouse",
        "Ada Whitlock",
        None,
        0,
        "epub",
        None,
        ("#2d6a4f", "#d8f3dc"),
    ),
    ("demo-10", EBOOKS, "The Paper Comet", "Lio Marchetti", None, 0, "epub", None, ("#3a0ca3", "#f72585")),
    (
        "demo-11",
        EBOOKS,
        "Field Guide to Imaginary Birds",
        "Hollis Grey",
        None,
        0,
        "pdf",
        None,
        ("#606c38", "#fefae0"),
    ),
    (
        "demo-12",
        EBOOKS,
        "The Orchard in Winter",
        "Mara Ellison",
        None,
        0,
        "epub",
        (ORCHARD, "2"),
        ("#1d3557", "#a8dadc"),
    ),
]
LISTENING = {"demo-1": 0.42, "demo-4": 0.18, "demo-7": 0.73}
READING = {"demo-9": 0.35}


def library() -> dict[str, dict]:
    items = {}
    for n, (item_id, lib, title, author, narrator, hours, ebook, series, _) in enumerate(BOOKS):
        tracks = 1 if lib == AUDIO else 0
        s = {**series[0], "sequence": series[1]} if series else None
        author_id = "author-" + re.sub(r"[^a-z]+", "-", author.lower()).strip("-")
        item = _book(
            item_id,
            lib,
            title,
            (author_id, author),
            tracks=tracks,
            duration=hours * 3600,
            ebook=ebook,
            series=s,
        )
        md = item["media"]["metadata"]
        md["narrators"] = [narrator] if narrator else []
        md["publisher"] = "Lantern & Pine"
        md["publishedYear"] = str(2016 + n % 9)
        md["genres"] = ["Fiction"]
        md["description"] = f"A made-up book for Bookend's demo library: {title}, by {author}."
        item["addedAt"] = item["updatedAt"] = NOW - n * DAY
        items[item_id] = item
    if os.environ.get("BOOKEND_DEMO_HOSTILE") == "1":
        items.update(hostile(len(items)))
    return items


# For the quality checks only (BOOKEND_DEMO_HOSTILE=1, .github/scripts/start_copy.sh):
# a book whose title, author and description are HTML, as a file's own
# details or a podcast feed could be. The website must show them as text and
# run none of it. Never in screenshots.
HOSTILE_TITLE = '<img src=x onerror="alert(1)"> Script Kitty'


def hostile(n: int) -> dict[str, dict]:
    item = _book(
        "demo-hostile",
        AUDIO,
        HOSTILE_TITLE,
        ("author-hostile", '<svg onload="alert(2)"> Ann Onload'),
        tracks=1,
        duration=3600,
        ebook=None,
        series=None,
    )
    md = item["media"]["metadata"]
    md["narrators"] = ["<script>alert(3)</script>"]
    md["publisher"] = "Lantern & Pine"
    md["genres"] = ["Fiction"]
    md["description"] = (
        "<p>Made up. <b>Bold</b> stays, the rest goes: <script>alert(4)</script>"
        '<a href="javascript:alert(5)">a bad link</a> <img src=x onerror="alert(6)">'
        '<iframe src="https://example.com"></iframe></p>'
    )
    item["addedAt"] = item["updatedAt"] = NOW - n * DAY
    trap = _book(
        HOSTILE_EBOOK,
        EBOOKS,
        "The Booby-Trapped Book",
        ("author-hostile", "Ann Onload"),
        tracks=0,
        ebook="epub",
        series=None,
    )
    trap["media"]["metadata"]["genres"] = ["Fiction"]
    trap["addedAt"] = trap["updatedAt"] = NOW - (n + 1) * DAY
    return {"demo-hostile": item, HOSTILE_EBOOK: trap}


# An ebook whose pages try to run scripts (a script file, inline scripts,
# on...= attributes, javascript: links) and link to another site: the reader
# must show its words and run none of it (frontend/src/reader/safety.js). Its
# page also has a style block and a style attribute, which Bookend's page rules
# would refuse inline: the reader must still show both (foliate/restyle.js).
HOSTILE_EBOOK = "demo-hostile-ebook"
_CHAPTER = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>One</title><script src="trap.js"></script>
<script>parent.document.title = "RAN A SCRIPT";</script>
<style>#words { border-left: 3px solid; }</style></head>
<body onload="parent.document.title = 'RAN ONLOAD'">
<h1>Chapter one</h1>
<p id="words" onclick="parent.document.title = 'RAN ONCLICK'">The words of chapter one are here.</p>
<p id="tinted" style="border-right: 5px solid">A styled line.</p>
<p><a id="bad" href="javascript:parent.document.title='RAN A LINK'">a bad link</a>
<a id="outside" href="https://example.com/">a link to another site</a></p>
<p><img src="nothing.png" alt="" onerror="parent.document.title = 'RAN ONERROR'"/></p>
<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" onload="parent.document.title = 'RAN SVG'"><rect width="10" height="10"/></svg>
</body></html>
"""


def hostile_epub() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "</rootfiles></container>",
        )
        z.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0" encoding="utf-8"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">demo-trap</dc:identifier>'
            "<dc:title>The Booby-Trapped Book</dc:title><dc:language>en</dc:language>"
            '<meta property="dcterms:modified">2026-12-30T00:00:00Z</meta></metadata>'
            '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            '<item id="one" href="one.xhtml" media-type="application/xhtml+xml" properties="scripted"/>'
            '<item id="trap" href="trap.js" media-type="application/javascript"/></manifest>'
            '<spine><itemref idref="one"/></spine></package>',
        )
        z.writestr(
            "OEBPS/nav.xhtml",
            '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head><body>'
            '<nav epub:type="toc"><ol><li><a href="one.xhtml">Chapter one</a></li></ol></nav></body></html>',
        )
        z.writestr("OEBPS/one.xhtml", _CHAPTER)
        z.writestr("OEBPS/trap.js", 'parent.document.title = "RAN A SCRIPT FILE";')
    return buf.getvalue()


def progress() -> dict[str, dict]:
    out = {}
    for item_id, part in LISTENING.items():
        duration = library()[item_id]["media"]["duration"]
        out[item_id] = {
            "libraryItemId": item_id,
            "episodeId": None,
            "progress": part,
            "currentTime": duration * part,
            "isFinished": False,
            "ebookProgress": 0,
            "lastUpdate": NOW - len(out) * 3_600_000,
        }
    for item_id, part in READING.items():
        out[item_id] = {
            "libraryItemId": item_id,
            "episodeId": None,
            "progress": 0,
            "currentTime": 0,
            "isFinished": False,
            "ebookProgress": part,
            "lastUpdate": NOW - 7_200_000,
        }
    return out


def _font(size: int, bold: bool = False):
    for name in ("georgiab.ttf", "DejaVuSerif-Bold.ttf") if bold else ("georgia.ttf", "DejaVuSerif.ttf"):
        for folder in ("C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu", "/Library/Fonts"):
            try:
                return ImageFont.truetype(str(Path(folder) / name), size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width:
            line = trial
        else:
            lines.append(line)
            line = word
    return [*lines, line]


def _plain_cover() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (600, 600), "#334155").save(out, "JPEG", quality=85)
    return out.getvalue()


def cover(item_id: str) -> bytes:
    """A plain drawn cover: two colours, the title and the author."""
    book = next((b for b in BOOKS if b[0] == item_id), None)
    if book is None:  # the checks' HTML-named book: a plain cover, no words
        return _plain_cover()
    title, author, (dark, light) = book[2], book[3], book[8]
    w, h = (600, 600) if book[1] == AUDIO else (600, 900)
    img = Image.new("RGB", (w, h), dark)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, int(h * 0.62), w, h), fill=light)
    band = int(h * 0.62)
    draw.ellipse((w * 0.74, band - w * 0.2, w * 0.9, band - w * 0.04), outline=light, width=8)
    big, small = _font(58, bold=True), _font(32)
    y = int(h * 0.12)
    for line in _wrap(draw, title, big, w - 90):
        draw.text((45, y), line, font=big, fill=light)
        y += 70
    draw.text((45, int(h * 0.62) + 40), author.upper(), font=small, fill=dark)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


COVER = re.compile(r"^/api/items/([^/]+)/cover$")
FILE = re.compile(r"^/api/items/([^/]+)/file/([^/]+)$")


def square_cover(title: str, byline: str, dark: str, light: str) -> bytes:
    """A drawn square cover for a podcast, an album or an artist."""
    img = Image.new("RGB", (600, 600), dark)
    draw = ImageDraw.Draw(img)
    draw.ellipse((330, 330, 640, 640), fill=light)
    big, small = _font(54, bold=True), _font(30)
    y = 60
    for line in _wrap(draw, title, big, 510):
        draw.text((45, y), line, font=big, fill=light)
        y += 66
    draw.text((45, y + 20), byline, font=small, fill=light)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


SHADES = [("#1f3b4d", "#f2c14e"), ("#3b2a4d", "#a9d6e5"), ("#26453a", "#f4a261"), ("#4a2b2b", "#e9d8a6")]


def _silence(seconds: int = 180, rate: int = 8000) -> bytes:
    """Three minutes of silence as a WAV file, which every browser plays."""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)  # 8-bit, where 128 is silence
        w.setframerate(rate)
        w.writeframes(bytes([128]) * seconds * rate)
    return out.getvalue()


SILENCE = _silence()


def silence(request: httpx.Request) -> httpx.Response:
    """The silence, with byte ranges the way Audiobookshelf and Navidrome send audio."""
    headers = {"content-type": "audio/wav", "accept-ranges": "bytes"}
    wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", request.headers.get("range", ""))
    if not wanted:
        return httpx.Response(200, content=SILENCE, headers=headers)
    first = int(wanted.group(1))
    last = min(int(wanted.group(2) or len(SILENCE) - 1), len(SILENCE) - 1)
    if first >= len(SILENCE):
        return httpx.Response(416, headers={"content-range": f"bytes */{len(SILENCE)}"})
    headers["content-range"] = f"bytes {first}-{last}/{len(SILENCE)}"
    return httpx.Response(206, content=SILENCE[first : last + 1], headers=headers)


def music_transport(navidrome: FakeNavidrome) -> httpx.MockTransport:
    """The stand-in Navidrome, with drawn covers and silence that plays."""

    def handle(request: httpx.Request) -> httpx.Response:
        response = navidrome.handle(request)
        view = request.url.path.rsplit("/", 1)[-1].removesuffix(".view")
        if response.status_code not in (200, 206):
            return response
        if view == "stream":
            return silence(request)
        if view == "getCoverArt":
            art = request.url.params.get("id", "")
            title, byline = "", ""
            if art in navidrome.albums:
                title, byline = navidrome.albums[art]["name"], navidrome.albums[art]["artist"]
            elif art in navidrome.artists:
                title = navidrome.artists[art]["name"]
            elif art in navidrome.playlists:
                title, byline = navidrome.playlists[art]["name"], "Playlist"
            dark, light = SHADES[sum(map(ord, art)) % len(SHADES)]
            return httpx.Response(
                200, content=square_cover(title, byline, dark, light), headers={"content-type": "image/jpeg"}
            )
        return response

    return httpx.MockTransport(handle)


def comic_page(page: int) -> bytes:
    """A drawn comic page: panels and its number. Every seventh is wide."""
    w, h = (1600, 1200) if page % 7 == 6 else (800, 1200)
    shades = [("#22313f", "#f4d35e"), ("#3d2c48", "#9ad1d4"), ("#2d4739", "#f7a072"), ("#4a2c2a", "#e9d8a6")]
    dark, light = shades[page % len(shades)]
    img = Image.new("RGB", (w, h), "#f5f1e8")
    draw = ImageDraw.Draw(img)
    pad, gap = 40, 24
    rows = [(pad, 420), (420 + gap, 760), (760 + gap, h - pad)]
    for i, (top, bottom) in enumerate(rows):
        cols = 1 if i == 1 else 2
        width = (w - 2 * pad - (cols - 1) * gap) / cols
        for c in range(cols):
            left = pad + c * (width + gap)
            draw.rectangle(
                (left, top, left + width, bottom),
                fill=dark if (i + c) % 2 else light,
                outline="#111",
                width=6,
            )
    label = f"Page {page + 1}" + ("  (wide)" if w > h else "")
    font = _font(72, bold=True)
    box = draw.textbbox((0, 0), label, font=font)
    x, y = (w - (box[2] - box[0])) / 2, 420 + gap + (340 - (box[3] - box[1])) / 2
    draw.text((x, y), label, font=font, fill="#ffffff" if dark else "#111")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


# The stand-in Kavita's series carry real comics' names; the demo, whose
# pages end up in screenshots and the quality checks' reports, shows made-up ones.
COMIC_NAMES = {"Saga": "The Lamplighters", "Akira": "Glass Harbor", "AKIRA": "GLASS HARBOR"}


def _made_up(node):
    if isinstance(node, dict):
        return {key: _made_up(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_made_up(value) for value in node]
    if isinstance(node, str):
        for real, invented in COMIC_NAMES.items():
            node = node.replace(real, invented)
    return node


def comic_transport(kavita: FakeKavita) -> httpx.MockTransport:
    """The stand-in Kavita with made-up names, sending drawn pages instead of
    placeholder bytes."""
    kavita.series = _made_up(kavita.series)
    kavita.volumes = _made_up(kavita.volumes)

    def handle(request: httpx.Request) -> httpx.Response:
        response = kavita.handle(request)
        if request.url.path == "/api/Reader/image" and response.status_code == 200:
            page = int(request.url.params["page"])
            return httpx.Response(200, content=comic_page(page), headers={"content-type": "image/jpeg"})
        return response

    return httpx.MockTransport(handle)


def transport(fake: FakeAbs) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        m = COVER.match(request.url.path)
        played = FILE.match(request.url.path)
        shows = fake.library.podcasts.items
        if request.method == "GET" and played and fake.handle(request).status_code in (200, 206):
            return silence(request)
        if request.method == "GET" and m and m.group(1) in shows:
            show = shows[m.group(1)]["media"]["metadata"]
            dark, light = SHADES[len(show["title"]) % len(SHADES)]
            return httpx.Response(
                200,
                content=square_cover(show["title"], show["author"], dark, light),
                headers={"content-type": "image/jpeg"},
            )
        if request.method == "GET" and request.url.path == f"/api/items/{HOSTILE_EBOOK}/ebook":
            if HOSTILE_EBOOK in fake.library.items:
                return httpx.Response(
                    200, content=hostile_epub(), headers={"content-type": "application/epub+zip"}
                )
        if request.method == "GET" and m and m.group(1) in fake.library.items:
            return httpx.Response(200, content=cover(m.group(1)), headers={"content-type": "image/jpeg"})
        response = fake.handle(request)
        if request.url.path.endswith("/personalized") and response.status_code == 200:
            shelves = json.loads(response.content)
            for shelf in shelves:
                if shelf["id"] == "recent-series":
                    shelf["entities"] = [LANTERN, ORCHARD]
                    shelf["total"] = 2
            return httpx.Response(200, json=shelves)
        return response

    return httpx.MockTransport(handle)


def main() -> None:
    import uvicorn

    from bookend.config import settings
    from bookend.main import create_app
    from bookend.services import descriptions, rating_lookups

    fake = FakeAbs()
    fake.library.items = library()
    fake.library.progress["u-root"] = progress()
    nowhere = httpx.MockTransport(lambda request: httpx.Response(404))
    descriptions.transport = nowhere  # no Open Library lookups
    rating_lookups.transport = nowhere  # nor for age ratings,
    rating_lookups.google_transport = nowhere  # nor Google Books
    # A made-up newer release, so the admins' "new version" note can be seen
    # without asking GitHub.
    release = {
        "tag_name": "v9.9.9",
        "html_url": "https://github.com/mrjustinstudio/bookend/releases/tag/v9.9.9",
        "prerelease": False,
        "draft": False,
    }
    github = httpx.MockTransport(lambda request: httpx.Response(200, json=release))
    books = transport(fake)
    comics = comic_transport(FakeKavita())
    music = music_transport(FakeNavidrome())
    app = create_app(
        abs_transport=books,
        kavita_transport=comics,
        navidrome_transport=music,
        web_transport=nowhere,
        github_transport=github,
        abs_socket=fake.live.connect,
    )
    # The stand-in Kavita's made-up key, Navidrome's made-up account and an
    # Audiobookshelf admin key the stand-in makes up as it starts (acting as its
    # root user), so comics, music and Users work straight away.
    from bookend.db import SessionLocal, init_db
    from bookend.services import connections

    init_db()
    with SessionLocal() as db:
        connections.save(db, connections.ABS_ADMIN, fake.api_key("u-root"), "demo", books)
        connections.save(db, connections.KAVITA, KAVITA_KEY, "demo", comics)
        connections.save_navidrome(db, MUSIC_URL, MUSIC_USER, MUSIC_PASSWORD, "demo", music)
    print(  # noqa: T201 (a script for people, not the server)
        f"Bookend demo: http://127.0.0.1:{settings.port}  (Robin / root password 1; data in {settings.data_dir})"
    )
    # BOOKEND_DEMO_HOST=0.0.0.0 inside a container (the quality checks, .github/scripts/start_copy.sh).
    uvicorn.run(
        app, host=os.environ.get("BOOKEND_DEMO_HOST", "127.0.0.1"), port=settings.port, log_level="warning"
    )


if __name__ == "__main__":
    main()
