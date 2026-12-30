"""Bookmarks with notes: audiobook ones through Audiobookshelf's own bookmark
API (so they sync with its apps), ebook ones kept by Bookend."""

from __future__ import annotations

from bookend.db import SessionLocal
from bookend.models import Account, EbookBookmark

from .fake_library import ARMADA, PHM

BOOK = PHM  # in the stand-in library


def test_audio_bookmarks_are_audiobookshelfs_own(root, abs_server):
    url = f"/api/items/{BOOK}/bookmarks/audio"
    assert root.get(url).json() == {"bookmarks": []}

    r = root.post(url, json={"time": 125.678, "note": "  Chapter 3: the bridge  "})
    assert r.status_code == 200, r.text
    [made] = r.json()["bookmarks"]
    assert made["time"] == 125.68 and made["note"] == "Chapter 3: the bridge" and made["created_at"] > 0

    # Kept in Audiobookshelf, as its apps make them.
    [kept] = abs_server.bookmarks["u-root"]
    assert (
        kept["libraryItemId"] == BOOK and kept["time"] == 125.68 and kept["title"] == "Chapter 3: the bridge"
    )

    # One made in Audiobookshelf's own app shows too, in time order.
    abs_server.bookmarks["u-root"].append(
        {"libraryItemId": BOOK, "title": "Start", "time": 3, "createdAt": 1}
    )
    abs_server.bookmarks["u-root"].append(
        {"libraryItemId": ARMADA, "title": "Other book", "time": 1, "createdAt": 1}
    )
    assert [b["note"] for b in root.get(url).json()["bookmarks"]] == ["Start", "Chapter 3: the bridge"]

    r = root.put(url, json={"time": 125.68, "note": "Where the bridge falls"})
    assert [b["note"] for b in r.json()["bookmarks"]] == ["Start", "Where the bridge falls"]

    r = root.delete(url, params={"time": 3})
    assert [b["time"] for b in r.json()["bookmarks"]] == [125.68]
    # Removing one that's already gone is fine.
    assert root.delete(url, params={"time": 3}).status_code == 200


def test_audio_bookmarks_need_words_and_a_real_book(root):
    url = f"/api/items/{BOOK}/bookmarks/audio"
    assert root.post(url, json={"time": 10, "note": "   "}).status_code == 422
    assert root.post(url, json={"time": -1, "note": "x"}).status_code == 422
    assert (
        root.post("/api/items/no-such-book/bookmarks/audio", json={"time": 1, "note": "x"}).status_code == 404
    )
    assert root.put(url, json={"time": 99, "note": "nothing here"}).status_code == 404


def test_audio_bookmarks_belong_to_each_person(root, kid, abs_server):
    root.post(f"/api/items/{BOOK}/bookmarks/audio", json={"time": 10, "note": "Robin's"})
    assert kid.get(f"/api/items/{BOOK}/bookmarks/audio").json() == {"bookmarks": []}
    assert "u-kid" not in abs_server.bookmarks or abs_server.bookmarks["u-kid"] == []


def test_ebook_bookmarks_are_kept_by_bookend(root):
    url = f"/api/items/{BOOK}/bookmarks/ebook"
    assert root.get(url).json() == {"bookmarks": []}
    later = {
        "location": "epubcfi(/6/14!/4/2)",
        "fraction": 0.62,
        "label": "Chapter 7",
        "note": "Read this aloud",
    }
    early = {"location": "epubcfi(/6/4!/4/2)", "fraction": 0.05, "label": "Chapter 1"}
    root.post(url, json=later)
    r = root.post(url, json=early)
    assert r.status_code == 200, r.text
    found = r.json()["bookmarks"]
    assert [b["label"] for b in found] == ["Chapter 1", "Chapter 7"]  # from the start of the book on
    assert found[0]["note"] == "" and found[1]["note"] == "Read this aloud"

    # The same place again changes the note instead of making another.
    found = root.post(url, json={**early, "note": "The opening line"}).json()["bookmarks"]
    assert len(found) == 2 and found[0]["note"] == "The opening line"

    first = found[0]["id"]
    found = root.put(f"{url}/{first}", json={"note": "Changed"}).json()["bookmarks"]
    assert found[0]["note"] == "Changed" and found[0]["updated_at"] >= found[0]["created_at"]
    found = root.delete(f"{url}/{first}").json()["bookmarks"]
    assert [b["label"] for b in found] == ["Chapter 7"]
    assert root.delete(f"{url}/{first}").status_code == 404
    assert root.put(f"{url}/{first}", json={"note": "x"}).status_code == 404


def test_ebook_bookmarks_are_private_to_each_person(root, kid):
    url = f"/api/items/{BOOK}/bookmarks/ebook"
    [mine] = root.post(url, json={"location": "epubcfi(/6/4)", "fraction": 0.1}).json()["bookmarks"]
    assert kid.get(url).json() == {"bookmarks": []}
    assert kid.put(f"{url}/{mine['id']}", json={"note": "not yours"}).status_code == 404
    assert kid.delete(f"{url}/{mine['id']}").status_code == 404
    # Nor can it be reached through another book.
    assert root.delete(f"/api/items/{ARMADA}/bookmarks/ebook/{mine['id']}").status_code == 404
    assert root.get(url).json()["bookmarks"][0]["id"] == mine["id"]


def test_ebook_bookmarks_check_what_they_are_given(root):
    url = f"/api/items/{BOOK}/bookmarks/ebook"
    assert root.post(url, json={"location": "", "fraction": 0.1}).status_code == 422
    assert root.post(url, json={"location": "x", "fraction": 1.5}).status_code == 422
    assert root.post(url, json={"location": "x", "fraction": 0.1, "note": "n" * 2001}).status_code == 422


def test_deleting_an_account_takes_its_ebook_bookmarks(root):
    root.post(f"/api/items/{BOOK}/bookmarks/ebook", json={"location": "epubcfi(/6/4)", "fraction": 0.1})
    with SessionLocal() as db:
        assert db.query(EbookBookmark).count() == 1
        db.delete(db.query(Account).filter_by(username="Robin").one())
        db.commit()
        assert db.query(EbookBookmark).count() == 0


def test_bookmarks_need_signing_in(client):
    assert client.get(f"/api/items/{BOOK}/bookmarks/audio").status_code == 401
    assert client.get(f"/api/items/{BOOK}/bookmarks/ebook").status_code == 401
