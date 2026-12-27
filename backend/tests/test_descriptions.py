"""Descriptions for books whose file has none, or only a note about the file:
from Open Library, then Audible (through Audiobookshelf's search)."""

from __future__ import annotations

import time

import pytest

from bookend.db import SessionLocal
from bookend.models import BookDescription
from bookend.services import descriptions

from .fake_library import PHM, RAMA

RAMA_WORDS = "An enormous cylinder enters the solar system, and a crew goes inside."


@pytest.fixture
def ol(no_open_library):
    return no_open_library


def _set(abs_server, item_id, **metadata):
    abs_server.library.items[item_id]["media"]["metadata"].update(metadata)


def _audible_asks(abs_server) -> list[dict]:
    return [
        s
        for s in abs_server.library.book_searches
        if s.get("author") == "" and s.get("provider") == "audible"
    ]


def test_file_notes_and_missing_descriptions_are_wanted():
    for words in (
        None,
        "",
        "  ",
        "<p> </p>",
        "Uploaded by notengo",
        "Converted with calibre",
        "scanned by someone",
    ):
        assert descriptions.wanted(words), words
    for words in (
        "About Project Hail Mary.",
        "A book made by hand.",
        "Created by a famous author, this novel",
    ):
        # Only a note that starts the description counts; "Created by a ..." is a sentence about the book.
        assert descriptions.wanted(words) is (words.startswith("Created by")), words


def test_people_splits_one_name_holding_several():
    book = {"authors": [{"id": "a", "name": "Marrs, Jim; Dolan, Richard M.; Zabel, Bryce"}]}
    assert descriptions.people(book) == ["Jim Marrs", "Richard M. Dolan", "Bryce Zabel"]
    assert descriptions.people({"authors": [], "author": "Arthur C. Clarke & Gentry Lee"}) == [
        "Arthur C. Clarke",
        "Gentry Lee",
    ]
    assert descriptions.people({"authors": [{"name": "Le Guin, Ursula K."}]}) == ["Le Guin, Ursula K."]


def test_open_library_text_drops_links():
    value = {"type": "/type/text", "value": "A [ship](https://x) arrives.\r\n----------\nSee also: [1]"}
    assert descriptions.open_library_text(value) == "A ship arrives."
    assert descriptions.open_library_text("Plain words.") == "Plain words."
    assert descriptions.open_library_text(None) is None


def test_a_file_note_is_replaced_by_open_library_and_kept(root, abs_server, ol):
    _set(abs_server, RAMA, description="Uploaded by notengo")
    ol.works = {
        "/works/OL2W": {
            "title": "Rama Revealed",
            "author_name": ["Arthur C. Clarke"],
            "description": "Another.",
        },
        "/works/OL1W": {
            "title": "Rendezvous with Rama",
            "author_name": ["Arthur C. Clarke"],
            "description": RAMA_WORDS,
        },
    }
    b = root.get(f"/api/items/{RAMA}").json()
    assert b["description"] == RAMA_WORDS
    assert b["description_source"] == "Open Library"
    assert [a["path"] for a in ol.asked] == ["/search.json", "/works/OL1W.json"]
    assert ol.asked[0]["title"] == "Rendezvous with Rama"
    # Kept: the next visit doesn't ask again.
    ol.works = {}
    assert root.get(f"/api/items/{RAMA}").json()["description"] == RAMA_WORDS
    assert len(ol.asked) == 2


def test_a_real_description_is_left_alone(root, abs_server, ol):
    b = root.get(f"/api/items/{RAMA}").json()
    assert b["description"] == "About Rendezvous with Rama."
    assert "description_source" not in b
    assert ol.asked == []


def test_audible_when_open_library_has_nothing(root, abs_server, ol):
    _set(abs_server, RAMA, description=None)
    ol.works = {
        "/works/OL1W": {"title": "Rendezvous with Rama", "author_name": ["Arthur C. Clarke"]}
    }  # no description
    abs_server.library.audible_descriptions = [
        {
            "title": "Rendezvous with Rama",
            "author": "Arthur C. Clarke",
            "description": "<p>Audible's words.</p>",
        }
    ]
    b = root.get(f"/api/items/{RAMA}").json()
    assert b["description"] == "<p>Audible's words.</p>"
    assert b["description_source"] == "Audible"
    # By title alone, so a wrong author doesn't send Audiobookshelf guessing.
    assert _audible_asks(abs_server) == [
        {"provider": "audible", "title": "Rendezvous with Rama", "author": "", "id": RAMA}
    ]


def test_another_book_isnt_used_and_the_note_is_hidden(root, abs_server, ol):
    _set(abs_server, RAMA, description="Uploaded by notengo")
    ol.works = {
        "/works/OL1W": {
            "title": "Rendezvous with Rama",
            "author_name": ["Someone Else"],
            "description": "Wrong.",
        },
        "/works/OL2W": {
            "title": "Rendezvous with Rama and more",
            "author_name": ["Arthur C. Clarke"],
            "description": "No.",
        },
    }
    abs_server.library.audible_descriptions = [
        {"title": "The City and the Stars", "author": "Arthur C. Clarke", "description": "Another book."},
        {"title": "Rendezvous with Rama", "author": "Arthur C. Clarke", "description": "Uploaded by someone"},
    ]
    b = root.get(f"/api/items/{RAMA}").json()
    assert b["description"] is None and "description_source" not in b
    assert not [a for a in ol.asked if a["path"].startswith("/works/")]
    # "Nothing found" is kept for a week, then asked again.
    root.get(f"/api/items/{RAMA}")
    assert len(_audible_asks(abs_server)) == 1
    with SessionLocal() as db:
        db.get(BookDescription, RAMA).checked_at = int(time.time()) - descriptions.RETRY_AFTER - 1
        db.commit()
    ol.works["/works/OL3W"] = {
        "title": "Rendezvous with Rama",
        "author_name": ["Arthur C. Clarke"],
        "description": RAMA_WORDS,
    }
    assert root.get(f"/api/items/{RAMA}").json()["description_source"] == "Open Library"


def test_a_subtitle_in_the_title_and_several_authors_in_one_name(root, abs_server, ol):
    _set(
        abs_server,
        PHM,
        title="A.D. After Disclosure: When the Government Finally Reveals the Truth About Alien Contact",
        authors=[{"id": "a", "name": "Marrs, Jim; Dolan, Richard M.; Zabel, Bryce"}],
        description="Uploaded by notengo",
    )
    # As Open Library has it: a shorter title, and only one of the three names.
    ol.works = {
        "/works/OL16299263W": {
            "title": "A.D., after disclosure",
            "author_name": ["Richard M. Dolan"],
            "description": {"type": "/type/text", "value": "What happens after the truth comes out."},
        }
    }
    b = root.get(f"/api/items/{PHM}").json()
    assert b["description"] == "What happens after the truth comes out."
    assert ol.asked[0]["title"] == "A.D. After Disclosure"


def test_the_isbn_is_asked_first(root, abs_server, ol):
    _set(abs_server, RAMA, description="", isbn="978-0-553-28789-9")
    ol.works = {
        "/works/OL1W": {
            "title": "Rendezvous with Rama",
            "author_name": ["Arthur C. Clarke"],
            "isbn": ["9780553287899"],
            "description": RAMA_WORDS,
        }
    }
    assert root.get(f"/api/items/{RAMA}").json()["description"] == RAMA_WORDS
    assert ol.asked[0]["isbn"] == "9780553287899"


def test_a_renamed_book_is_looked_up_again(root, abs_server, ol):
    _set(abs_server, RAMA, description="")
    ol.works = {
        "/works/OL1W": {
            "title": "Rendezvous with Rama",
            "author_name": ["Arthur C. Clarke"],
            "description": RAMA_WORDS,
        }
    }
    root.get(f"/api/items/{RAMA}")
    _set(abs_server, RAMA, title="Rama II")
    ol.works["/works/OL2W"] = {
        "title": "Rama II",
        "author_name": ["Arthur C. Clarke"],
        "description": "The second visit.",
    }
    assert root.get(f"/api/items/{RAMA}").json()["description"] == "The second visit."


def test_answers_found_the_old_way_are_looked_up_again(root, abs_server, ol):
    _set(abs_server, RAMA, description="")
    with SessionLocal() as db:
        db.add(
            BookDescription(
                item_id=RAMA,
                asked_title="Rendezvous with Rama",
                text=None,
                source="",
                checked_at=int(time.time()),
            )
        )
        db.commit()
    ol.works = {
        "/works/OL1W": {
            "title": "Rendezvous with Rama",
            "author_name": ["Arthur C. Clarke"],
            "description": RAMA_WORDS,
        }
    }
    assert root.get(f"/api/items/{RAMA}").json()["description"] == RAMA_WORDS


def test_sources_that_dont_answer_are_asked_again_within_the_hour(root, abs_server, ol):
    _set(abs_server, RAMA, description="Uploaded by notengo")
    ol.down = True
    abs_server.library.book_search_fails = True
    r = root.get(f"/api/items/{RAMA}")
    assert r.status_code == 200 and r.json()["description"] is None
    with SessionLocal() as db:
        row = db.get(BookDescription, RAMA)
        assert row.source == "failed"
        row.checked_at = int(time.time()) - descriptions.RETRY_FAILED_AFTER - 1
        db.commit()
    ol.down = False
    abs_server.library.book_search_fails = False
    ol.works = {
        "/works/OL1W": {
            "title": "Rendezvous with Rama",
            "author_name": ["Arthur C. Clarke"],
            "description": RAMA_WORDS,
        }
    }
    assert root.get(f"/api/items/{RAMA}").json()["description_source"] == "Open Library"
