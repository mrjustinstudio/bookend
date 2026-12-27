"""A Bookend with made-up books, for screenshots and for trying the website.

It runs the real server against the tests' stand-in Audiobookshelf
(backend/tests/fake_abs.py) with an invented library and drawn covers, in a
temporary data folder. Nothing leaves this computer, and nothing is kept.

    cd backend
    pip install -e '.[dev]'
    python ../scripts/demo_server.py            # then open http://127.0.0.1:7991

Sign in as "Robin" with the password "root password 1" (an Audiobookshelf root
user in the stand-in). Playing and reading need real files, so they don't work
here; browsing does. Build the website first (cd frontend && npm run build).
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))
os.environ["BOOKEND_DATA_DIR"] = tempfile.mkdtemp(prefix="bookend-demo-")
os.environ["BOOKEND_ABS_URL"] = "http://abs.demo"
os.environ.setdefault("BOOKEND_PORT", "7991")

import httpx  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from tests.fake_abs import FakeAbs  # noqa: E402
from tests.fake_kavita import FakeKavita  # noqa: E402
from tests.fake_library import AUDIO, EBOOKS, _book  # noqa: E402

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
    return items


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


def cover(item_id: str) -> bytes:
    """A plain drawn cover: two colours, the title and the author."""
    book = next(b for b in BOOKS if b[0] == item_id)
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


def transport(fake: FakeAbs) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        m = COVER.match(request.url.path)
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
    from bookend.services import descriptions

    fake = FakeAbs()
    fake.library.items = library()
    fake.library.progress["u-root"] = progress()
    nowhere = httpx.MockTransport(lambda request: httpx.Response(404))
    descriptions.transport = nowhere  # no Open Library lookups
    app = create_app(
        abs_transport=transport(fake),
        kavita_transport=FakeKavita().transport,
        web_transport=nowhere,
        abs_socket=fake.live.connect,
    )
    print(  # noqa: T201 (a script for people, not the server)
        f"Bookend demo: http://127.0.0.1:{settings.port}  (Robin / root password 1; data in {settings.data_dir})"
    )
    uvicorn.run(app, host="127.0.0.1", port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
