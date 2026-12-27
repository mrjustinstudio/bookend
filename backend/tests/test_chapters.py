"""Finding chapters for audiobooks that have none: the admin list, the
preview (which saves nothing) and "Save chapters"."""

from __future__ import annotations

import pytest

from bookend.services.chapters import fit

from .fake_library import ARMADA, PHM, RAMA, SOLO


@pytest.fixture
def solo(abs_server):
    return abs_server.library.add_book_without_chapters()


def starts(chapters):
    return [c["start"] for c in chapters]


def test_only_admins_can_use_it(kid, solo):
    assert kid.get("/api/admin/chapters/missing").status_code == 403
    assert kid.get(f"/api/admin/chapters/{solo}").status_code == 403
    r = kid.post(f"/api/admin/chapters/{solo}", json={"asin": "B08G9PRS1K", "count": 3})
    assert r.status_code == 403


def test_lists_audiobooks_with_one_chapter_or_none(root, solo, abs_server):
    abs_server.library.items[ARMADA]["media"]["chapters"] = [
        {"id": 0, "start": 0, "end": 43_000, "title": "All"}
    ]
    r = root.get("/api/admin/chapters/missing")
    assert r.status_code == 200, r.text
    data = r.json()
    found = {b["id"]: b for b in data["books"]}
    assert set(found) == {SOLO, ARMADA}  # Project Hail Mary has two; ebooks have no audio
    assert found[SOLO] == {
        "id": SOLO,
        "library_id": "lib-audio",
        "library": "Audiobooks",
        "title": "The Lone File",
        "author": "Andy Weir",
        "duration": 3600.0,
        "chapters": 0,
        "files": 1,
        "asin": "B08G9PRS1K",
        "cover": found[SOLO]["cover"],
    }
    assert found[ARMADA]["chapters"] == 1 and found[ARMADA]["asin"] is None
    assert data["checked"] == 3
    assert abs_server.library.chapter_lookups == []  # listing never asks Audible


def test_preview_fits_audibles_chapters_and_saves_nothing(root, solo, abs_server):
    r = root.get(f"/api/admin/chapters/{solo}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["asin"] == "B08G9PRS1K" and data["region"] == "us"
    assert data["book"]["chapters"] == 0 and data["book"]["files"] == 1
    assert data["book"]["file_types"] == ["mp3"]
    audible = data["audible"]
    assert audible["found"] == 3 and audible["accurate"] is True
    assert (audible["length"], audible["intro"], audible["outro"]) == (3605.0, 2.0, 3.0)
    as_is, no_intro = audible["ways"]["as_is"], audible["ways"]["no_intro"]
    assert starts(as_is["chapters"]) == [0.0, 62.0, 1862.0]
    assert starts(no_intro["chapters"]) == [0.0, 60.0, 1860.0]
    assert [c["title"] for c in no_intro["chapters"]] == ["Opening Credits", "Chapter 1", "Chapter 2"]
    assert no_intro["chapters"][-1]["end"] == 3600.0
    assert as_is["percent_off"] == -0.14  # the file is 5 s shorter than Audible's
    assert no_intro["percent_off"] == 0.0  # ... exactly the intro and outro
    assert audible["suggested"] == "no_intro"
    assert abs_server.library.chapter_lookups == [{"asin": "B08G9PRS1K", "region": "us"}]
    assert abs_server.library.chapter_saves == []
    assert abs_server.library.items[SOLO]["media"]["chapters"] == []


def test_a_book_without_an_asin_asks_for_one(root, abs_server):
    solo = abs_server.library.add_book_without_chapters(asin=None)
    data = root.get(f"/api/admin/chapters/{solo}").json()
    assert data["asin"] is None and data["audible"] is None
    assert abs_server.library.chapter_lookups == []
    typed = root.get(f"/api/admin/chapters/{solo}", params={"asin": " b08g9prs1k "}).json()
    assert typed["asin"] == "B08G9PRS1K" and typed["audible"]["found"] == 3


def test_wrong_asins_and_regions_get_plain_answers(root, solo, abs_server):
    # The book and the ASIN tried stay on the page, with what went wrong.
    data = root.get(f"/api/admin/chapters/{solo}", params={"asin": "nope"}).json()
    assert data["audible"] is None and "10 letters and numbers" in data["problem"]
    assert data["book"]["title"] == "The Lone File"
    assert abs_server.library.chapter_lookups == []  # never sent on
    data = root.get(f"/api/admin/chapters/{solo}", params={"asin": "B000000000"}).json()
    assert data["asin"] == "B000000000" and "weren't found" in data["problem"]
    data = root.get(f"/api/admin/chapters/{solo}", params={"region": "uk"}).json()
    assert data["asin"] == "B08G9PRS1K" and data["problem_status"] == 404
    assert root.get(f"/api/admin/chapters/{solo}", params={"region": "gb"}).status_code == 422
    assert abs_server.library.chapter_lookups[-1] == {"asin": "B08G9PRS1K", "region": "uk"}
    r = root.post(f"/api/admin/chapters/{solo}", json={"asin": "B000000000", "count": 3})
    assert r.status_code == 404 and "weren't found" in r.json()["detail"]
    assert abs_server.library.chapter_saves == []


def test_books_without_audio_have_no_chapters_to_find(root, abs_server):
    r = root.get(f"/api/admin/chapters/{RAMA}")
    assert r.status_code == 409 and "no audio" in r.json()["detail"]


def test_save_writes_the_fitted_list_to_audiobookshelf(root, solo, abs_server):
    r = root.post(
        f"/api/admin/chapters/{solo}",
        json={"asin": "B08G9PRS1K", "region": "us", "no_intro": True, "count": 3},
    )
    assert r.status_code == 200, r.text
    assert r.json()["saved"] == 3 and r.json()["changed"] is True
    [sent] = abs_server.library.chapter_saves
    assert sent["user"] == "u-root"
    assert sent["chapters"] == [
        {"id": 0, "start": 0.0, "end": 60.0, "title": "Opening Credits"},
        {"id": 1, "start": 60.0, "end": 1860.0, "title": "Chapter 1"},
        {"id": 2, "start": 1860.0, "end": 3600.0, "title": "Chapter 2"},
    ]
    # Every app sees them now, and the book leaves the list.
    book = root.get(f"/api/items/{solo}").json()
    assert [c["title"] for c in book["chapters"]] == ["Opening Credits", "Chapter 1", "Chapter 2"]
    assert solo not in {b["id"] for b in root.get("/api/admin/chapters/missing").json()["books"]}


def test_save_as_audible_has_it(root, solo, abs_server):
    r = root.post(f"/api/admin/chapters/{solo}", json={"asin": "B08G9PRS1K", "count": 3})
    assert r.status_code == 200, r.text
    assert starts(abs_server.library.chapter_saves[0]["chapters"]) == [0.0, 62.0, 1862.0]


def test_save_refuses_when_audibles_list_changed_since_the_preview(root, solo, abs_server):
    r = root.post(f"/api/admin/chapters/{solo}", json={"asin": "B08G9PRS1K", "count": 4})
    assert r.status_code == 409 and "Look again" in r.json()["detail"]
    assert abs_server.library.chapter_saves == []


def test_save_says_when_audiobookshelf_wont_let_this_admin_change_books(root, solo, abs_server):
    abs_server.library.can_update["u-root"] = False
    r = root.post(f"/api/admin/chapters/{solo}", json={"asin": "B08G9PRS1K", "count": 3})
    assert r.status_code == 403 and "Can Update" in r.json()["detail"]
    assert abs_server.library.items[SOLO]["media"]["chapters"] == []


def test_save_checks_what_it_is_sent(root, solo):
    assert root.post(f"/api/admin/chapters/{solo}", json={"asin": "B08G9", "count": 3}).status_code == 422
    assert (
        root.post(f"/api/admin/chapters/{solo}", json={"asin": "B08G9PRS1K", "count": 0}).status_code == 422
    )
    bad_region = {"asin": "B08G9PRS1K", "count": 3, "region": "xx"}
    assert root.post(f"/api/admin/chapters/{solo}", json=bad_region).status_code == 422
    assert (
        root.post(f"/api/admin/chapters/{PHM}x", json={"asin": "B08G9PRS1K", "count": 3}).status_code == 404
    )


def test_a_copy_much_shorter_than_audibles_is_flagged(root, abs_server):
    solo = abs_server.library.add_book_without_chapters(duration=3_000.0)
    audible = root.get(f"/api/admin/chapters/{solo}").json()["audible"]
    assert audible["ways"]["as_is"]["percent_off"] < -16
    assert abs(audible["ways"]["no_intro"]["percent_off"]) > audible["warn_percent"]
    assert audible["ways"]["as_is"]["chapters"][-1]["end"] == 3000.0
    # A mark past the end of this file is left out.
    short = fit(
        [{"title": "A", "start": 0}, {"title": "B", "start": 2900}, {"title": "C", "start": 3100}], 3000
    )
    assert [c["title"] for c in short] == ["A", "B"] and short[-1]["end"] == 3000


def test_fit_keeps_marks_in_order_and_names_blank_ones():
    chapters = [
        {"title": "Intro", "start": 0},
        {"title": "", "start": 1.5},  # inside the intro: squeezed out by the shift
        {"title": "", "start": 100},
        {"title": "x" * 300, "start": 200},
    ]
    out = fit(chapters, 500, shift=2)
    assert starts(out) == [0.0, 98.0, 198.0]
    assert out[1]["title"] == "Chapter 2"
    assert len(out[2]["title"]) == 200
    assert [c["end"] for c in out] == [98.0, 198.0, 500]
