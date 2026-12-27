"""Finding a book's ASIN on Audible when Audiobookshelf has none: the search
(which saves nothing), Audible's cover pictures passed through Bookend, and
saving the ASIN on the book only when the admin ticks it."""

from __future__ import annotations

import httpx
import pytest

from bookend.main import create_app

from .fake_library import SOLO

COVER = "51Cs5y+1bFL._SL500_.jpg"


class FakePictures:
    """Amazon's picture server, as far as Bookend uses it."""

    def __init__(self):
        self.asked: list[str] = []
        self.down = False
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        self.asked.append(str(request.url))
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "big.jpg":
            return httpx.Response(200, content=b"x" * 3_100_000, headers={"content-type": "image/jpeg"})
        if name == "page.jpg":
            return httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"})
        if name == "moved.jpg":
            return httpx.Response(302, headers={"location": "http://192.168.1.1/"})
        if name == COVER:
            return httpx.Response(200, content=b"\xff\xd8cover", headers={"content-type": "image/jpeg"})
        return httpx.Response(404)


@pytest.fixture
def pictures():
    return FakePictures()


@pytest.fixture
def app(abs_server, kavita_server, pictures):
    return create_app(
        abs_transport=abs_server.transport,
        kavita_transport=kavita_server.transport,
        web_transport=pictures.transport,
    )


@pytest.fixture
def solo(abs_server):
    """The one-file book, with no ASIN in Audiobookshelf."""
    return abs_server.library.add_book_without_chapters(asin=None)


def test_finds_the_book_on_audible_and_suggests_the_closest_length(root, solo, abs_server):
    r = root.get(f"/api/admin/chapters/{solo}/matches")
    assert r.status_code == 200, r.text
    data = r.json()
    library = abs_server.library
    assert library.book_searches == [
        {"provider": "audible", "title": "The Lone File", "author": "Andy Weir", "id": SOLO}
    ]
    assert data["book"]["asin"] is None and data["book"]["author"] == "Andy Weir"
    assert data["search"] == {"title": "The Lone File", "author": "Andy Weir", "region": "us"}
    # The repeat and the one without a proper ASIN are left out; ASINs are
    # upper case.
    assert [m["asin"] for m in data["matches"]] == ["B000ABRIDG", "B08G9PRS1K", "B0OTHER123"]
    abridged, right, other = data["matches"]
    assert right == {
        "asin": "B08G9PRS1K",
        "title": "The Lone File",
        "subtitle": "A Novel",
        "author": "Andy Weir",
        "narrator": "Ray Porter",
        "year": "2021",
        "length": 3600.0,
        "percent_off": 0.0,
        "abridged": False,
        "cover": f"/api/admin/chapters/covers/{COVER}",
    }
    assert abridged["abridged"] and abridged["length"] == 1860.0 and abridged["percent_off"] > 90
    assert other["cover"] is None  # pictures from anywhere but Amazon's address aren't passed on
    assert data["suggested"] == "B08G9PRS1K"  # closest in length, not Audible's first
    # Searching saves nothing and fetches no chapters.
    assert library.chapter_lookups == [] and library.chapter_saves == [] and library.media_updates == []


def test_search_takes_a_typed_title_author_and_store(root, solo, abs_server):
    r = root.get(
        f"/api/admin/chapters/{solo}/matches", params={"title": "Lone", "author": "", "region": "uk"}
    )
    assert r.status_code == 200, r.text
    assert abs_server.library.book_searches[-1] == {
        "provider": "audible.uk",
        "title": "Lone",
        "author": "",
        "id": SOLO,
    }
    assert r.json()["search"] == {"title": "Lone", "author": "", "region": "uk"}


def test_search_with_nothing_found(root, solo, abs_server):
    abs_server.library.book_search = []
    data = root.get(f"/api/admin/chapters/{solo}/matches").json()
    assert data["matches"] == [] and data["suggested"] is None


def test_search_problems(root, kid, solo, abs_server):
    assert kid.get(f"/api/admin/chapters/{solo}/matches").status_code == 403
    assert root.get(f"/api/admin/chapters/{solo}/matches", params={"region": "xx"}).status_code == 422
    assert root.get(f"/api/admin/chapters/{solo}/matches", params={"title": "x" * 301}).status_code == 422
    abs_server.library.book_search_fails = True
    r = root.get(f"/api/admin/chapters/{solo}/matches")
    assert r.status_code == 502
    assert "type the ASIN" in r.json()["detail"]


def test_a_picked_match_previews_like_a_typed_asin(root, solo, abs_server):
    r = root.get(f"/api/admin/chapters/{solo}", params={"asin": "B08G9PRS1K"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["asin"] == "B08G9PRS1K" and data["book"]["asin"] is None
    assert data["audible"]["found"] == 3


def test_saves_the_asin_on_the_book_only_when_ticked(root, solo, abs_server):
    library = abs_server.library
    save = {"asin": "B08G9PRS1K", "count": 3}
    r = root.post(f"/api/admin/chapters/{solo}", json=save)
    assert r.status_code == 200, r.text
    assert r.json()["asin_saved"] is None
    assert library.media_updates == [] and library.items[SOLO]["media"]["metadata"]["asin"] is None

    r = root.post(f"/api/admin/chapters/{solo}", json={**save, "keep_asin": True})
    assert r.status_code == 200, r.text
    assert r.json()["asin_saved"] is True
    assert library.media_updates == [
        {"item": SOLO, "user": "u-root", "body": {"metadata": {"asin": "B08G9PRS1K"}}}
    ]
    assert library.items[SOLO]["media"]["metadata"]["asin"] == "B08G9PRS1K"

    # Already on the book: nothing more to save.
    r = root.post(f"/api/admin/chapters/{solo}", json={**save, "keep_asin": True})
    assert r.json()["asin_saved"] is None and len(library.media_updates) == 1
    # And the next look needs no search.
    assert root.get(f"/api/admin/chapters/{solo}").json()["audible"]["found"] == 3


def test_chapters_stay_saved_when_the_asin_cant_be(root, solo, abs_server, monkeypatch):
    library = abs_server.library
    monkeypatch.setattr(
        library, "_update_media", lambda *a: httpx.Response(500, text="Internal Server Error")
    )
    r = root.post(f"/api/admin/chapters/{solo}", json={"asin": "B08G9PRS1K", "count": 3, "keep_asin": True})
    assert r.status_code == 200, r.text
    assert r.json()["saved"] == 3 and r.json()["asin_saved"] is False
    assert len(library.chapter_saves) == 1


def test_audible_covers_come_through_bookend(root, kid, pictures):
    r = root.get(f"/api/admin/chapters/covers/{COVER}")
    assert r.status_code == 200, r.text
    assert r.content == b"\xff\xd8cover" and r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "private, max-age=86400"
    assert pictures.asked == [f"https://m.media-amazon.com/images/I/{COVER}"]
    assert kid.get(f"/api/admin/chapters/covers/{COVER}").status_code == 403


def test_only_amazons_pictures_and_only_pictures(root, pictures):
    for name in ("x.gif", "a%2Fb.jpg", "..", "x" * 130 + ".jpg"):
        assert root.get(f"/api/admin/chapters/covers/{name}").status_code in (404, 422), name
    assert root.get("/api/admin/chapters/covers/missing.jpg").status_code == 404
    assert root.get("/api/admin/chapters/covers/page.jpg").status_code == 404
    assert root.get("/api/admin/chapters/covers/moved.jpg").status_code == 404  # redirects aren't followed
    assert root.get("/api/admin/chapters/covers/big.jpg").status_code == 502
    assert all(url.startswith("https://m.media-amazon.com/images/I/") for url in pictures.asked)
    pictures.down = True
    assert root.get(f"/api/admin/chapters/covers/{COVER}").status_code == 502
