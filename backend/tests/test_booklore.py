"""Moving over from BookLore or Grimmory (services/booklore.py, api/moving.py):
one person's shelves, finished books, places and bookmarks, read once with
their own sign-in, shown first, then saved with a backup, safe to repeat and
undoable. Made-up books and people only (tests/fake_booklore.py)."""

from __future__ import annotations

import csv
import io
import logging

import pytest

from bookend.db import SessionLocal
from bookend.models import EbookBookmark, ImportRun, PersonalCollection, PersonalCollectionItem
from bookend.services import backups, booklore, versions
from bookend.services.abs import AbsAuthError, AbsError

from . import fake_booklore as bl
from .fake_library import ARMADA, PHM, RAMA, RAMA2, SOLO


@pytest.fixture
def booklore_server(monkeypatch):
    fake = bl.FakeBookLore()
    monkeypatch.setattr(booklore, "transport", fake.transport)
    return fake


@pytest.fixture
def ready(root, abs_server, booklore_server):
    """BookLore's address set by an admin, and Bookend's books with the ids
    BookLore's have."""
    lib = abs_server.library
    lib.items[PHM]["media"]["metadata"]["isbn"] = bl.HAIL_MARY_ISBN
    lib.items[ARMADA]["media"]["metadata"]["asin"] = bl.ARMADA_ASIN
    lib.items[RAMA2]["media"]["metadata"]["isbn"] = versions.isbn_key(bl.RAMA_TWO_ISBN10)
    lib.add_book_without_chapters(asin=None)  # "The Lone File" by Andy Weir
    r = root.put("/api/admin/move-over", json={"address": bl.ADDRESS + "/"})
    assert r.status_code == 200, r.text
    assert r.json() == {"booklore_address": bl.ADDRESS}
    return booklore_server


SIGN_IN = {"username": bl.USER, "password": bl.PASSWORD}


def look(client) -> dict:
    r = client.post("/api/move-over/booklore/look", json=SIGN_IN)
    assert r.status_code == 200, r.text
    return r.json()


def by_title(rows: list[dict]) -> dict[str, dict]:
    return {r["title"]: r for r in rows}


# --- the address ------------------------------------------------------------------------


def test_only_admins_set_where_booklore_is(root, kid):
    assert kid.get("/api/admin/move-over").status_code == 403
    assert kid.put("/api/admin/move-over", json={"address": bl.ADDRESS}).status_code == 403
    assert root.get("/api/admin/move-over").json() == {"booklore_address": ""}
    assert kid.get("/api/move-over").json()["booklore"] == {"ready": False}
    for bad in (
        "booklore.test",
        "ftp://booklore.test",
        "http://someone:secret@booklore.test",
        "http://x/?a=1",
    ):
        r = root.put("/api/admin/move-over", json={"address": bad})
        assert r.status_code == 400, bad
    assert root.put("/api/admin/move-over", json={"address": "https://books.example/booklore"}).json() == {
        "booklore_address": "https://books.example/booklore"
    }
    assert kid.get("/api/move-over").json()["booklore"] == {"ready": True}
    # Empty turns it off.
    assert root.put("/api/admin/move-over", json={"address": " "}).json() == {"booklore_address": ""}


def test_nothing_to_do_until_an_admin_turns_it_on(root, booklore_server):
    r = root.post("/api/move-over/booklore/look", json=SIGN_IN)
    assert r.status_code == 409 and "Users" in r.json()["detail"]
    assert booklore_server.calls == []


# --- looking ----------------------------------------------------------------------------


def test_a_wrong_password_is_said_plainly_and_never_kept(ready, root, caplog):
    caplog.set_level(logging.DEBUG)
    r = root.post("/api/move-over/booklore/look", json={"username": bl.USER, "password": "not it at all"})
    assert r.status_code == 400
    assert r.json()["detail"] == "BookLore didn't accept that user name and password."
    look(root)
    assert (
        "not it at all" not in caplog.text and bl.PASSWORD not in caplog.text and bl.TOKEN not in caplog.text
    )
    with SessionLocal() as db:
        kept = " ".join(f"{r.summary}{r.left}{r.undo}" for r in db.query(ImportRun))
    assert bl.PASSWORD not in kept


def test_the_preview_shows_what_would_come_and_saves_nothing(ready, root, abs_server):
    before = {k: dict(v) for k, v in abs_server.library.progress["u-root"].items()}
    out = look(root)
    assert out["found"] == 7 and out["nothing"] == 1  # "Never Opened": unread, on no shelf

    rows = by_title(out["rows"])
    assert set(rows) == {"Project Hail Mary", "Rendezvous with Rama", "Armada", "Rama II"}

    hail = rows["Project Hail Mary"]
    assert hail["how"] == "isbn" and hail["sure"]
    [place] = hail["changes"]
    assert place["what"] == "place" and place["kind"] == "audio" and place["item_id"] == PHM
    assert place["seconds"] == 20_000.0 and not place["near"]

    rama = rows["Rendezvous with Rama"]
    assert rama["how"] == "title"
    assert [c["what"] for c in rama["changes"]] == ["finished", "shelf"]
    assert rama["changes"][1]["name"] == "Favourites"
    assert rama["left"] == [{"what": "Your rating (4)", "why": "Bookend has no ratings of your own"}]

    armada = rows["Armada"]
    assert armada["how"] == "asin"
    assert [(c["what"], c.get("name")) for c in armada["changes"]] == [
        ("shelf", "Favourites"),
        ("shelf", "Road trip"),
        ("bookmark", None),
    ]
    # 61 s into the second of three tracks of a 43,000 s book.
    assert armada["changes"][2]["seconds"] == pytest.approx(43_000 / 3 + 61, abs=0.01)

    rama2 = rows["Rama II"]
    assert rama2["how"] == "isbn"  # its ISBN-10 is the same book as Bookend's ISBN-13
    assert [(c["what"], c.get("location")) for c in rama2["changes"]] == [("place", "12"), ("bookmark", "5")]
    assert rama2["left"] == [{"what": "The status \u201cPaused\u201d", "why": "Bookend has no such status"}]

    [unsure] = out["choose"]
    assert unsure["title"] == "The Lone File" and not unsure["sure"]
    assert [m["item_id"] for m in unsure["matches"]] == [SOLO]
    assert [m["title"] for m in out["missing"]] == ["A Book Bookend Lacks"]

    # Nothing saved yet, and nothing asked of BookLore but reading.
    assert abs_server.library.progress["u-root"] == before
    assert ready.writes() == []
    assert not [b for b in backups.list_all() if b["kind"] == "before-import"]


def test_a_newer_place_in_bookend_stays(ready, root, abs_server):
    abs_server.library.progress["u-root"][PHM]["lastUpdate"] = 1_800_000_000_000  # 2027
    rows = by_title(look(root)["rows"])
    assert "Project Hail Mary" in rows  # still listed, saying why nothing changes
    assert rows["Project Hail Mary"]["changes"] == []
    assert rows["Project Hail Mary"]["kept"] == ["Bookend's place is newer, so it stays"]


# --- bringing it over -----------------------------------------------------------------------


def test_bringing_it_over_backs_up_first_then_saves_what_was_chosen(ready, root, abs_server):
    out = look(root)
    r = root.post(
        "/api/move-over/booklore/bring",
        json={"token": out["token"], "picked": {str(bl.UNSURE): SOLO}, "skip": []},
    )
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["summary"] == {"books": 5, "finished": 1, "places": 3, "shelves": 3, "bookmarks": 2, "left": 3}

    # The backup came first.
    [made] = [b for b in backups.list_all() if b["kind"] == "before-import"]
    assert made["schema_version"] is not None

    mine = abs_server.library.progress["u-root"]
    assert mine[PHM]["currentTime"] == 20_000.0
    assert mine[RAMA]["isFinished"] is True
    assert mine[RAMA2]["ebookLocation"] == "12" and mine[RAMA2]["ebookProgress"] == 0.3
    # The one picked by hand: "how far in" from the start of its one file.
    assert mine[SOLO]["currentTime"] == 600.0

    with SessionLocal() as db:
        shelves = {c.name: c for c in db.query(PersonalCollection)}
        assert set(shelves) == {"Favourites", "Road trip"}
        held = {
            (i.collection_id, i.item_id)
            for i in db.query(PersonalCollectionItem).filter(PersonalCollectionItem.source == "abs")
        }
        assert held == {
            (shelves["Favourites"].id, RAMA),
            (shelves["Favourites"].id, ARMADA),
            (shelves["Road trip"].id, ARMADA),
        }
        [mark] = db.query(EbookBookmark).all()
        assert (mark.item_id, mark.location, mark.label, mark.note) == (RAMA2, "5", "The map", "Look again")
        assert mark.fraction == 0.125  # page 5 of 40 (its place: page 12 at 30%)
    [audio] = abs_server.bookmarks["u-root"]
    assert audio["libraryItemId"] == ARMADA and audio["title"] == "The drone fight"

    # What didn't come, with why, and as a file to keep.
    left = {(row["title"], row["what"]): row["why"] for row in run["left"]}
    assert left == {
        ("A Book Bookend Lacks", "Everything"): "Not found in your library",
        ("Rendezvous with Rama", "Your rating (4)"): "Bookend has no ratings of your own",
        ("Rama II", "The status \u201cPaused\u201d"): "Bookend has no such status",
    }
    r = root.get(f"/api/move-over/runs/{run['id']}/left.csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["Title", "Author", "What", "Why"] and len(rows) == 1 + len(run["left"])
    assert root.get(f"/api/move-over/runs/{run['id']}/left.json").json()["left"] == run["left"]
    assert root.get("/api/move-over").json()["last"]["id"] == run["id"]
    assert ready.writes() == []

    # The preview is used up.
    again = root.post("/api/move-over/booklore/bring", json={"token": out["token"]})
    assert again.status_code == 409


def test_running_it_again_brings_nothing_twice(ready, root, abs_server):
    out = look(root)
    root.post("/api/move-over/booklore/bring", json={"token": out["token"], "picked": {str(bl.UNSURE): SOLO}})
    second = look(root)
    assert second["rows"] == [] and second["same"] == 4
    r = root.post(
        "/api/move-over/booklore/bring", json={"token": second["token"], "picked": {str(bl.UNSURE): SOLO}}
    )
    assert r.json()["summary"]["books"] == 0
    with SessionLocal() as db:
        assert db.query(PersonalCollection).count() == 2
        assert db.query(PersonalCollectionItem).count() == 3
        assert db.query(EbookBookmark).count() == 1
    assert len(abs_server.bookmarks["u-root"]) == 1


def test_books_left_out_or_not_picked_stay_as_they_were(ready, root, abs_server):
    out = look(root)
    r = root.post("/api/move-over/booklore/bring", json={"token": out["token"], "skip": [str(bl.HAIL_MARY)]})
    left = {row["title"]: row["why"] for row in r.json()["left"] if row["what"] == "Everything"}
    assert left["Project Hail Mary"] == "You left it out"
    assert left["The Lone File"] == "You didn't pick which book it is"
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 14_500.0
    assert SOLO not in abs_server.library.progress["u-root"]


def test_a_pick_must_be_one_of_the_choices(ready, root, abs_server):
    out = look(root)
    r = root.post(
        "/api/move-over/booklore/bring", json={"token": out["token"], "picked": {str(bl.UNSURE): PHM}}
    )
    assert r.status_code == 200
    assert any(row["title"] == "The Lone File" and row["what"] == "Everything" for row in r.json()["left"])


def test_undo_puts_back_what_it_replaced(ready, root, abs_server):
    out = look(root)
    run = root.post(
        "/api/move-over/booklore/bring", json={"token": out["token"], "picked": {str(bl.UNSURE): SOLO}}
    ).json()
    r = root.post(f"/api/move-over/runs/{run['id']}/undo")
    assert r.status_code == 200, r.text
    assert r.json() == {"undone": True, "kept": 0, "failed": 0}

    mine = abs_server.library.progress["u-root"]
    assert mine[PHM]["currentTime"] == 14_500.0
    assert mine[RAMA]["isFinished"] is False and mine[RAMA]["ebookProgress"] == 0.4
    assert RAMA2 not in mine and SOLO not in mine  # they had no progress before
    with SessionLocal() as db:
        assert db.query(PersonalCollection).count() == 0
        assert db.query(EbookBookmark).count() == 0
    assert abs_server.bookmarks["u-root"] == []
    assert root.post(f"/api/move-over/runs/{run['id']}/undo").status_code == 409
    assert root.get("/api/move-over").json()["last"]["undone_at"]


def test_undo_keeps_what_was_read_since(ready, root, abs_server):
    out = look(root)
    run = root.post("/api/move-over/booklore/bring", json={"token": out["token"]}).json()
    abs_server.library.progress["u-root"][PHM]["lastUpdate"] += 10 * 60_000  # listened on afterwards
    abs_server.library.progress["u-root"][PHM]["currentTime"] = 21_000.0
    assert root.post(f"/api/move-over/runs/{run['id']}/undo").json()["kept"] == 1
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 21_000.0


def test_each_person_brings_and_undoes_only_their_own(ready, root, kid, abs_server):
    out = look(root)
    assert kid.post("/api/move-over/booklore/bring", json={"token": out["token"]}).status_code == 409
    run = root.post("/api/move-over/booklore/bring", json={"token": out["token"]}).json()
    assert kid.post(f"/api/move-over/runs/{run['id']}/undo").status_code == 404
    assert kid.get(f"/api/move-over/runs/{run['id']}/left.csv").status_code == 404
    # The kid sees only the audiobooks, so the ebooks aren't found for them.
    kids = look(kid)
    assert {r["title"] for r in kids["missing"]} >= {"Rendezvous with Rama", "Rama II"}


def test_too_many_tries_wait(ready, root):
    for _ in range(booklore.MAX_LOOKS):
        root.post("/api/move-over/booklore/look", json={"username": bl.USER, "password": "wrong"})
    r = root.post("/api/move-over/booklore/look", json=SIGN_IN)
    assert r.status_code == 429


def test_an_older_booklore_without_bookmarks_still_works(ready, root):
    ready.no_bookmarks = True
    rows = by_title(look(root)["rows"])
    assert [c["what"] for c in rows["Armada"]["changes"]] == ["shelf", "shelf"]


def test_an_address_that_isnt_booklore_says_so(ready, root, monkeypatch):
    import httpx

    monkeypatch.setattr(
        booklore, "transport", httpx.MockTransport(lambda r: httpx.Response(200, text="<html>"))
    )
    r = root.post("/api/move-over/booklore/look", json=SIGN_IN)
    assert r.status_code == 502 and "doesn't answer like BookLore" in r.json()["detail"]
    monkeypatch.setattr(
        booklore, "transport", httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("no")))
    )
    r = root.post("/api/move-over/booklore/look", json=SIGN_IN)
    assert r.status_code == 502 and "couldn't reach BookLore" in r.json()["detail"]


# --- the pieces -----------------------------------------------------------------------------


def test_booklore_scales_become_bookends():
    e = booklore.entry(
        {
            "id": 9,
            "metadata": {"title": "X", "authors": ["A B"], "isbn10": "0-306-40615-2"},
            "epubProgress": {"cfi": "epubcfi(/6/4!/4/2/1:0)", "percentage": 43.2},
            "cbxProgress": {"page": 7, "percentage": 50},
            "audiobookProgress": {"positionMs": 1500, "trackIndex": 2, "percentage": 1},
            "koreaderProgress": {"percentage": 10},
            "lastReadTime": "2026-12-01T10:00:00",  # no zone: UTC
            "dateFinished": 1_764_000_000,  # seconds
        },
        [],
    )
    assert e["isbns"] == ["9780306406157"]
    assert e["places"][0] == {"kind": "ebook", "cfi": "epubcfi(/6/4!/4/2/1:0)", "fraction": 0.432}
    assert e["places"][1] == {"kind": "comic", "page": 7, "fraction": 0.5}
    assert e["places"][2]["ms"] == 1500 and e["places"][2]["track"] == 2
    assert e["other"] == []  # KOReader's place only counts when there's no other
    assert e["read_at"] == booklore._ms("2026-12-01T10:00:00+00:00")  # the later of the two
    assert e["finished_at"] == 1_764_000_000_000
    assert booklore._ms("2026-12-01T10:00:00Z") == booklore._ms("2026-12-01T10:00:00")


def test_track_places_count_from_the_start_of_the_book():
    b = booklore.Book("x", "T", "A", True, "", 300.0)
    tracks = [{"index": 1, "duration": 100}, {"index": 2, "duration": 100}, {"index": 3, "duration": 100}]
    assert booklore.track_starts(tracks) == [0.0, 100.0, 200.0]
    assert booklore._audio_seconds(5000, 2, b, tracks, 0.68) == (205.0, False)
    # Tracks that don't line up: "how far in" instead, marked near.
    assert booklore._audio_seconds(5000, 7, b, tracks, 0.5) == (150.0, True)
    assert booklore._audio_seconds(5000, 7, b, tracks) == (None, False)


def test_a_csv_cell_never_runs_as_a_formula():
    run = ImportRun(left='[{"title": "=HYPERLINK(\\"x\\")", "author": "", "what": "-1", "why": "ok"}]')
    text = booklore.left_csv(run)
    assert "'=HYPERLINK" in text and ",'-1," in text


# --- what the second read found ---------------------------------------------------------------


def bring(client, out: dict, **extra) -> dict:
    r = client.post("/api/move-over/booklore/bring", json={"token": out["token"], **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_an_audiobook_place_without_how_far_in_keeps_its_time():
    b = booklore.Book("x", "T", "A", True, "", 3600.0)
    # BookLore said where but not how far in: the time stands, it isn't moved to the start.
    assert booklore._audio_seconds(1_800_000, 0, b, [], 0.0) == (1800.0, False)
    assert booklore._audio_seconds(1_800_000, 0, b, [], None) == (1800.0, False)


def test_undo_counts_from_each_write_not_from_the_start(ready, root, abs_server, monkeypatch):
    out = look(root)
    real = booklore._now_ms
    started: list[int] = []

    def long_run() -> int:
        # The move-over started 90 s before it wrote anything (a big library).
        if not started:
            started.append(real() - 90_000)
            return started[0]
        return real()

    monkeypatch.setattr(booklore, "_now_ms", long_run)
    run = bring(root, out)
    monkeypatch.setattr(booklore, "_now_ms", real)
    assert root.post(f"/api/move-over/runs/{run['id']}/undo").json()["kept"] == 0
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 14_500.0


def test_an_undo_audiobookshelf_turns_down_can_be_tried_again(ready, root, abs_server, monkeypatch):
    run = bring(root, look(root))
    real = booklore.bookmarks_.remove_audio
    tries: list[str] = []

    def busy_once(abs_, item_id, seconds):
        tries.append(item_id)
        if len(tries) == 1:
            raise AbsError("Audiobookshelf is busy", 503)
        return real(abs_, item_id, seconds)

    monkeypatch.setattr(booklore.bookmarks_, "remove_audio", busy_once)
    first = root.post(f"/api/move-over/runs/{run['id']}/undo").json()
    assert first == {"undone": False, "kept": 0, "failed": 1}
    assert len(abs_server.bookmarks["u-root"]) == 1  # still there
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 14_500.0  # the rest went back
    assert not root.get("/api/move-over").json()["last"]["undone_at"]
    again = root.post(f"/api/move-over/runs/{run['id']}/undo").json()
    assert again == {"undone": True, "kept": 0, "failed": 0}
    assert abs_server.bookmarks["u-root"] == []


def test_a_preview_is_brought_over_once_at_a_time(ready, root, abs_server, monkeypatch):
    out = look(root)
    [account_id] = list(booklore._waiting)
    booklore._bringing.add(account_id)  # one is under way
    r = root.post("/api/move-over/booklore/bring", json={"token": out["token"]})
    assert r.status_code == 409 and r.json()["detail"] == booklore.ALREADY
    booklore._bringing.discard(account_id)

    # One that stops before saving anything puts the preview back.
    real = booklore._tracks
    monkeypatch.setattr(booklore, "_tracks", lambda *a: (_ for _ in ()).throw(RuntimeError("stopped")))
    with pytest.raises(RuntimeError):
        root.post("/api/move-over/booklore/bring", json={"token": out["token"]})
    monkeypatch.setattr(booklore, "_tracks", real)
    assert bring(root, out)["summary"]["books"] == 4
    assert root.post("/api/move-over/booklore/bring", json={"token": out["token"]}).status_code == 409


def test_bookends_own_rows_are_saved_after_audiobookshelfs(ready, root, monkeypatch):
    order: list[str] = []
    for name in ("_apply_abs", "_add_to_shelf", "_add_ebook_mark"):
        real = getattr(booklore, name)

        def spy(*a, _real=real, _name=name, **k):
            order.append("abs" if _name == "_apply_abs" else "db")
            return _real(*a, **k)

        monkeypatch.setattr(booklore, name, spy)
    bring(root, look(root))
    # The database is written in one short go at the end, not held while Audiobookshelf is asked.
    assert "abs" in order and "db" in order and order == sorted(order)


def test_two_copies_of_one_book_bring_the_newer_place(ready, root, abs_server):
    older = next(b for b in bl.books() if b["id"] == bl.HAIL_MARY)
    older.update(
        id=108,
        lastReadTime="2026-06-01T10:00:00Z",  # newer than Bookend's place, older than the other copy
        audiobookProgress={"positionMs": 5_000_000, "trackIndex": 0, "percentage": 8.6},
    )
    ready.books.append(older)  # after the newer one, so "the last one wins" would be wrong
    run = bring(root, look(root))
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 20_000.0
    left = {(row["title"], row["what"]): row["why"] for row in run["left"]}
    assert left[("Project Hail Mary", "The place")] == "Another copy of it in BookLore was read more recently"


def test_what_wasnt_read_is_on_the_list(ready, root, monkeypatch):
    monkeypatch.setattr(booklore, "MAX_BOOKMARK_BOOKS", 1)
    monkeypatch.setattr(booklore, "MAX_BOOKS", 6)
    out = look(root)
    assert out["too_many"] == 1
    left = {(row["title"], row["what"]): row["why"] for row in bring(root, out)["left"]}
    assert left[("1 more book", "Everything")] == "Bookend reads up to 6 books from BookLore"
    # Only the book read most recently ("The Lone File") had its bookmarks read.
    assert left[("Armada", "Its bookmarks")] == "Bookend reads bookmarks from the 1 books read most recently"


def test_another_editions_place_opens_at_the_start(ready, root, abs_server):
    rama = next(b for b in ready.books if b["id"] == bl.RAMA)
    rama.update(
        readStatus="READING",
        dateFinished=None,
        lastReadTime="2026-12-28T10:00:00Z",
        epubProgress={"cfi": "epubcfi(/6/8!/4/2/1:0)", "percentage": 60.0},
    )
    mine = abs_server.library.progress["u-root"]
    mine[RAMA].update(ebookLocation="epubcfi(/6/2!/4/2/1:0)", lastUpdate=1)  # older, in Bookend's edition
    row = by_title(look(root)["rows"])["Rendezvous with Rama"]
    [place] = [c for c in row["changes"] if c["what"] == "place"]
    assert place["near"] and "location" not in place  # found by title: maybe another edition
    bring(root, look(root))
    assert mine[RAMA]["ebookProgress"] == 0.6 and mine[RAMA]["ebookLocation"] == ""


def test_a_sign_in_that_runs_out_partway_keeps_what_was_done(ready, root, abs_server, monkeypatch):
    real = booklore._apply_abs
    calls: list[int] = []

    def ends(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise AbsAuthError("signed out")
        return real(*a, **k)

    monkeypatch.setattr(booklore, "_apply_abs", ends)
    run = bring(root, look(root))
    assert run["summary"]["books"] == 1 and run["summary"]["places"] == 1
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 20_000.0
    assert not abs_server.library.progress["u-root"][RAMA].get("isFinished")
    assert any(row["why"] == booklore.SIGN_IN_ENDED for row in run["left"])
    monkeypatch.setattr(booklore, "_apply_abs", real)
    assert root.post(f"/api/move-over/runs/{run['id']}/undo").json()["undone"] is True
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 14_500.0


def test_page_bookmarks_follow_the_book_and_know_how_far_in():
    e = booklore.entry(
        {
            "id": 5,
            "metadata": {"title": "C", "authors": ["A"], "pageCount": 40},
            "primaryFile": {"bookType": "CBX", "filePath": "/c/A/C/c.cbz"},
        },
        [{"pageNumber": 10, "title": "Splash page"}],
    )
    assert e["bookmarks"] == [
        {"title": "Splash page", "note": "", "kind": "comic", "page": 10, "fraction": 0.25}
    ]


def test_similar_titles_are_only_offered_by_the_same_author():
    index = booklore.Index()
    index.add({"id": "c", "title": "Lantern Tide", "author": "Pell Arden"}, {})
    index.add({"id": "d", "title": "Lantern Tide", "author": "Mara Quill"}, {})
    e = {"isbns": [], "asin": "", "file_keys": [], "title": "The Lantern Tides", "authors": ["Pell Arden"]}
    assert index.find(e) == (["c"], "similar", False)
