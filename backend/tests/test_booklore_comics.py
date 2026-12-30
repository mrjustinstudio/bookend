"""Comics in the move-over from BookLore or Grimmory (services/booklore_comics.py):
a BookLore comic is found among Kavita's series (by its file, else its series
and issue number), and its place, finished mark and shelves land in Bookend's
own comic progress and collections. Only series the person may see.
Made-up comics and people only (tests/fake_booklore.py, tests/fake_kavita.py)."""

from __future__ import annotations

import pytest

from bookend.db import SessionLocal
from bookend.models import Account, ComicProgress, PersonalCollection, PersonalCollectionItem
from bookend.services import booklore, booklore_comics, everything, limits

from . import fake_booklore as bl
from .conftest import KID, sign_in
from .fake_kavita import KEY, SAGA
from .test_booklore import SIGN_IN, by_title
from .test_ratings import highest, read_kavita

# Each made-up comic's BookLore id.
ISSUE_ONE, ISSUE_TWO, SIMILAR, ONE_SHOT, TEEN = 201, 202, 204, 205, 206
# Kavita's chapters (fake_kavita): Saga #1 and #2 (28 pages each), Akira volumes 1 and 2.
SAGA_1, SAGA_2, AKIRA_1 = 1001, 1002, 2001


def _comic(book_id, title, path, **extra):
    return bl._book(book_id, title, ["Pell Arden"], [bl._file("CBX", path)], **extra)


@pytest.fixture
def booklore_server(monkeypatch):
    fake = bl.FakeBookLore()
    monkeypatch.setattr(booklore, "transport", fake.transport)
    return fake


@pytest.fixture
def comics_ready(root, abs_server, booklore_server, kavita_server):
    """BookLore's address set, Kavita connected, and a person's comics in BookLore."""
    assert root.put("/api/admin/move-over", json={"address": bl.ADDRESS}).status_code == 200
    assert root.put("/api/admin/connections/kavita", json={"key": KEY}).status_code == 200
    # Saga #1's file in Kavita, as Kavita names it.
    saga = next(v for v in kavita_server.volumes[SAGA] if v["id"] == 101)
    one = next(c for c in saga["chapters"] if c["id"] == SAGA_1)
    one["files"] = [{"filePath": "/comics/Saga/Saga 001.cbz", "pages": 28}]
    booklore_server.books = [
        _comic(
            ISSUE_ONE,
            "Saga #1",
            "/data/comics/Saga/Saga 001.cbz",
            metadata={"seriesName": "Saga", "comicMetadata": {"issueNumber": "1"}, "pageCount": 28},
            readStatus="READING",
            lastReadTime="2026-12-20T10:00:00Z",
            # BookLore counts pages from 1: page 10 is Kavita's page 9.
            cbxProgress={"page": 10, "percentage": 35.7},
            shelves=[{"id": 9, "name": "Space comics", "userId": 1, "publicShelf": False}],
        ),
        _comic(
            ISSUE_TWO,
            "Saga 2",
            "/elsewhere/saga-two.cbz",
            metadata={"seriesName": "Saga", "seriesNumber": 2.0},
            readStatus="READ",
            dateFinished="2026-12-01T08:00:00Z",
            shelves=[{"id": 9, "name": "Space comics", "userId": 1, "publicShelf": False}],
        ),
    ]
    booklore_server.bookmarks = {
        ISSUE_ONE: [{"id": 1, "bookId": ISSUE_ONE, "pageNumber": 4, "title": "Splash"}]
    }
    return booklore_server


def look(client) -> dict:
    r = client.post("/api/move-over/booklore/look", json=SIGN_IN)
    assert r.status_code == 200, r.text
    return r.json()


def bring(client, out: dict, **extra) -> dict:
    r = client.post("/api/move-over/booklore/bring", json={"token": out["token"], **extra})
    assert r.status_code == 200, r.text
    return r.json()


def places(username: str = "Robin") -> dict[int, ComicProgress]:
    with SessionLocal() as db:
        account = db.query(Account).filter_by(username=username).one()
        rows = db.query(ComicProgress).filter_by(account_id=account.id).all()
        db.expunge_all()
        return {r.chapter_id: r for r in rows}


def shelf_items(name: str) -> set[tuple[str, str]]:
    with SessionLocal() as db:
        c = db.query(PersonalCollection).filter_by(name=name).one()
        return {(i.source, i.item_id) for i in db.query(PersonalCollectionItem).filter_by(collection_id=c.id)}


def test_issue_numbers_compare_however_they_are_written():
    assert {booklore_comics.number_key(n) for n in ("1", "#001", 1.0, " 1 ")} == {"1"}
    assert booklore_comics.number_key("1.5") == "1.5"
    assert booklore_comics.number_key(None) == booklore_comics.number_key("") == ""
    # A file is compared by its folder and name, never by the folder alone.
    assert booklore_comics.file_keys("/comics/Saga/Saga 001.cbz") == {
        "saga/saga 001.cbz",
        "comics/saga/saga 001",
    }


def test_comics_are_found_in_kavita_by_file_then_by_issue(comics_ready, root):
    out = look(root)
    rows = by_title(out["rows"])
    assert set(rows) == {"Saga #1", "Saga 2"} and not out["missing"] and not out["comics_unreachable"]
    one, two = rows["Saga #1"], rows["Saga 2"]
    assert (one["how"], one["sure"]) == ("path", True)
    assert (two["how"], two["sure"]) == ("issue", True)
    assert one["matches"] == [
        {
            "item_id": "kavita-1001",
            "title": "Saga: #1: The Beginning",
            "author": "",
            "library": "Comics",
            "source": "kavita",
        }
    ]
    place = next(c for c in one["changes"] if c["what"] == "place")
    assert place["kind"] == "comic" and place["location"] == "10"
    # Both are one series: it goes on the shelf once (with the first).
    assert {c["what"] for c in one["changes"]} == {"place", "shelf"}
    assert {c["what"] for c in two["changes"]} == {"finished"}
    # Comics have no bookmarks in Bookend: said, not guessed.
    assert {"what": "A bookmark in the comic file", "why": "Bookend doesn't keep bookmarks in comics"} in one[
        "left"
    ]
    # Nothing is saved by looking.
    assert places() == {}


def test_bringing_comics_over_saves_bookends_own_places_and_shelves(comics_ready, root):
    run = bring(root, look(root))
    assert run["summary"] == {"books": 2, "finished": 1, "places": 1, "shelves": 1, "bookmarks": 0, "left": 1}
    saved = places()
    assert (saved[SAGA_1].page, saved[SAGA_1].pages, saved[SAGA_1].finished) == (9, 28, False)
    assert saved[SAGA_1].series_id == SAGA and saved[SAGA_1].series_name == "Saga"
    assert (saved[SAGA_2].page, saved[SAGA_2].finished) == (27, True)
    # Both issues are one series: it's in the collection once, as Kavita's series.
    assert shelf_items("Space comics") == {("kavita", str(SAGA))}
    # The comics page shows the place.
    r = root.get(f"/api/comics/series/{SAGA}")
    assert r.status_code == 200, r.text


def test_comics_come_over_once_and_a_newer_place_stays(comics_ready, root):
    bring(root, look(root))
    again = look(root)
    assert again["rows"] == [] and again["same"] == 2
    # Read further in Bookend since: BookLore's older place doesn't move it back.
    r = root.put(f"/api/comics/chapters/{SAGA_1}/place", json={"page": 20})
    assert r.status_code == 200, r.text
    comics_ready.books[0]["cbxProgress"] = {"page": 5, "percentage": 17.9}
    rows = by_title(look(root)["rows"])
    assert rows["Saga #1"]["changes"] == [] and rows["Saga #1"]["kept"] == [
        "Bookend's place is newer, so it stays"
    ]


def test_undo_puts_comic_places_back(comics_ready, root):
    with SessionLocal() as db:
        account = db.query(Account).filter_by(username="Robin").one()
        db.add(
            ComicProgress(
                account_id=account.id,
                chapter_id=SAGA_2,
                series_id=SAGA,
                series_name="Saga",
                chapter_title="#2",
                page=3,
                pages=28,
                finished=False,
                updated_at=1_000,
            )
        )
        db.commit()
    run = bring(root, look(root))
    assert places()[SAGA_2].finished
    r = root.post(f"/api/move-over/runs/{run['id']}/undo")
    assert r.status_code == 200 and r.json()["undone"] is True, r.text
    after = places()
    # The place it had comes back; the one the move-over made goes; so does the collection.
    assert SAGA_1 not in after
    assert (after[SAGA_2].page, after[SAGA_2].finished, after[SAGA_2].updated_at) == (3, False, 1_000)
    with SessionLocal() as db:
        assert db.query(PersonalCollection).filter_by(name="Space comics").count() == 0


def test_undo_keeps_a_comic_read_since(comics_ready, root, monkeypatch):
    run = bring(root, look(root))
    with SessionLocal() as db:
        row = db.query(ComicProgress).filter_by(chapter_id=SAGA_1).one()
        row.page, row.updated_at = 20, row.updated_at + 3600
        db.commit()
    r = root.post(f"/api/move-over/runs/{run['id']}/undo")
    assert r.json()["kept"] == 1
    assert places()[SAGA_1].page == 20


def test_a_similar_series_name_is_offered_to_pick(comics_ready, root):
    comics_ready.books = [
        _comic(
            SIMILAR,
            "Sagas 1",
            "/elsewhere/sagas-1.cbz",
            metadata={"seriesName": "Sagas", "comicMetadata": {"issueNumber": "1"}},
            readStatus="READ",
        )
    ]
    out = look(root)
    assert out["rows"] == [] and [r["title"] for r in out["choose"]] == ["Sagas 1"]
    assert [m["item_id"] for m in out["choose"][0]["matches"]] == ["kavita-1001"]
    # Not picked: nothing comes.
    assert bring(root, out)["summary"]["finished"] == 0
    out = look(root)
    run = bring(root, out, picked={str(SIMILAR): "kavita-1001"})
    assert run["summary"]["finished"] == 1 and places()[SAGA_1].finished


def test_a_pick_must_be_one_of_the_comics_offered(comics_ready, root):
    comics_ready.books = [
        _comic(
            SIMILAR,
            "Sagas 1",
            "/x/s.cbz",
            metadata={"seriesName": "Sagas", "comicMetadata": {"issueNumber": "1"}},
            readStatus="READ",
        )
    ]
    run = bring(root, look(root), picked={str(SIMILAR): "kavita-2001"})
    assert run["summary"]["finished"] == 0 and places() == {}


def test_a_one_shot_is_found_by_its_name(comics_ready, root, kavita_server):
    kavita_server.series[40] = {
        "id": 40,
        "name": "Lantern Tide",
        "localizedName": "",
        "libraryId": 1,
        "pages": 30,
    }
    kavita_server.volumes[40] = [
        {
            "id": 401,
            "minNumber": -100000,
            "name": "-100000",
            "chapters": [
                {
                    "id": 4001,
                    "range": "-100000",
                    "minNumber": -100000,
                    "maxNumber": -100000,
                    "sortOrder": 0,
                    "title": "Lantern Tide",
                    "titleName": "",
                    "isSpecial": False,
                    "pages": 30,
                }
            ],
        }
    ]
    kavita_server.chapter_series[4001] = 40
    everything.forget()
    comics_ready.books = [
        _comic(
            ONE_SHOT,
            "Lantern Tide",
            "/x/lt.cbz",
            readStatus="READING",
            cbxProgress={"page": 1, "percentage": 3.3},
        )
    ]
    rows = by_title(look(root)["rows"])
    assert (
        rows["Lantern Tide"]["how"] == "issue"
        and rows["Lantern Tide"]["matches"][0]["item_id"] == "kavita-4001"
    )
    bring(root, look(root))
    assert places()[4001].page == 0


def test_comics_above_someones_age_rating_are_never_found(app, root, comics_ready, kavita_server):
    # A teen profile that sees comics: Akira (Teen) shows, Saga (R18+) doesn't.
    kid_client = sign_in(app, KID)
    highest("kid", "teen", comics=True)
    assert read_kavita(kavita_server) == 2  # Saga is R18+, Akira is Teen
    limits.forget()
    comics_ready.books.append(
        _comic(
            TEEN,
            "Akira 1",
            "/x/akira.cbz",
            metadata={"seriesName": "Akira", "seriesNumber": 1},
            readStatus="READ",
        )
    )
    out = look(kid_client)
    titles = {r["title"]: r for r in out["rows"]}
    assert set(titles) == {"Akira 1"} and titles["Akira 1"]["matches"][0]["item_id"] == f"kavita-{AKIRA_1}"
    assert {r["title"] for r in out["missing"]} == {"Saga #1", "Saga 2"}
    # Nor can a pick reach a hidden one.
    run = bring(kid_client, out, picked={str(ISSUE_ONE): "kavita-1001"})
    assert SAGA_1 not in places("kid") and run["summary"]["finished"] == 1


def test_someone_without_comics_gets_no_kavita_matches(app, root, comics_ready):
    kid = sign_in(app, KID)
    with SessionLocal() as db:
        db.query(Account).filter_by(username="kid").one().comics = False
        db.commit()
    limits.forget()
    out = look(kid)
    assert out["rows"] == [] and {r["title"] for r in out["missing"]} == {"Saga #1", "Saga 2"}


def test_kavita_not_answering_is_said_and_nothing_breaks(comics_ready, root, kavita_server):
    kavita_server.down = True
    everything.forget()
    out = look(root)
    assert out["comics_unreachable"] is True and out["rows"] == []
    assert {r["title"] for r in out["missing"]} == {"Saga #1", "Saga 2"}


def test_without_kavita_comics_are_only_looked_for_in_audiobookshelf(root, booklore_server, abs_server):
    assert root.put("/api/admin/move-over", json={"address": bl.ADDRESS}).status_code == 200
    booklore_server.books = [
        _comic(ISSUE_ONE, "Saga #1", "/data/comics/Saga/Saga 001.cbz", readStatus="READ")
    ]
    out = look(root)
    assert out["comics_unreachable"] is False and [r["title"] for r in out["missing"]] == ["Saga #1"]


def test_booklore_is_only_ever_read(comics_ready, root):
    bring(root, look(root))
    assert comics_ready.writes() == []
