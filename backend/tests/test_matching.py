"""Automatic matching: scoring Audible's results, matching a book (filling
only empty fields), adding chapters, Needs a look, skipping and Undo."""

from __future__ import annotations

import pytest

from bookend.config import settings
from bookend.db import SessionLocal
from bookend.services import matching
from bookend.services.abs import AbsClient

from .fake_library import ARMADA, PHM, SOLO


def book(title="The Lone File", authors=("Andy Weir",), narrators=("Ray Porter",), duration=3600.0, **more):
    return {
        "id": SOLO,
        "title": title,
        "subtitle": "",
        "authors": list(authors),
        "narrators": list(narrators),
        "duration": duration,
        "abridged": False,
        **more,
    }


def result(title="The Lone File", author="Andy Weir", narrator="Ray Porter", length=3600.0, **more):
    return {
        "asin": "B08G9PRS1K",
        "title": title,
        "subtitle": None,
        "author": author,
        "narrator": narrator,
        "length": length,
        "abridged": False,
        **more,
    }


# --- scoring ----------------------------------------------------------------------


def test_titles_are_cleaned_the_way_audible_names_books():
    assert matching.clean_title("The Lone File (Unabridged)") == "The Lone File"
    assert matching.clean_title("Leviathan Wakes: The Expanse, Book 1") == "Leviathan Wakes"
    assert matching.clean_title("Dune, Book 1") == "Dune"
    assert matching.clean_title("Mort [Discworld 4] - A Novel") == "Mort"
    assert matching.plain("Café & Co.") == "cafe and co"


def test_the_right_recording_scores_full_marks():
    scored = matching.score(book(), result())
    assert scored["score"] == 100
    assert scored["parts"] == {"title": 35, "author": 25, "narrator": 15, "length": 25}
    # Audible's whole minutes don't cost anything.
    assert matching.score(book(duration=3629.0), result())["score"] == 100


def test_other_recordings_score_low():
    abridged = matching.score(
        book(),
        result(title="The Lone File (Abridged)", narrator="Someone Quick", length=1860.0, abridged=True),
    )
    assert abridged["score"] < 50
    other_narrator = matching.score(book(), result(narrator="Someone Else", length=4500.0))
    assert other_narrator["score"] == 60
    other_book = matching.score(book(), result(title="Project Hail Mary"))
    assert other_book["score"] < 85


def test_names_are_compared_whatever_their_spelling():
    assert matching.people_similarity(["J.R.R. Tolkien"], "J. R. R. Tolkien") == 1.0
    assert matching.people_similarity(["Tolkien, J.R.R."], "J.R.R. Tolkien") == 1.0
    assert matching.people_similarity(["Andy Weir"], "Someone Else, Andy Weir") == 1.0


def test_initials_are_the_names_they_start():
    same = [
        ("A.C. Clarke", "Arthur C. Clarke"),
        ("AC Clarke", "Arthur C. Clarke"),
        ("A. Clarke", "Arthur C. Clarke"),
        ("Arthur Clarke", "Arthur C. Clarke"),
        ("Clarke, Arthur C.", "Arthur C. Clarke"),
        ("JK Rowling", "J. K. Rowling"),
    ]
    for ours, theirs in same:
        assert matching.name_similarity(ours, theirs) >= matching.SAME_PERSON, (ours, theirs)
        assert matching.people_similarity([ours], theirs) >= 0.9
    for ours, theirs in [
        ("Arthur C. Clarke", "Mary Clarke"),
        ("Andy Weir", "Ray Porter"),
        ("Arthur C. Clarke", "Gentry Lee"),
    ]:
        assert matching.name_similarity(ours, theirs) < 0.6, (ours, theirs)


def test_titles_from_file_names():
    file_name = "A.C. Clarke - Dolphin Island - 001"
    assert matching.clean_title(file_name, ["A.C. Clarke"]) == "Dolphin Island"
    assert matching.clean_title(file_name, ["Arthur C. Clarke"]) == "Dolphin Island"
    assert matching.clean_title("01 - Dolphin Island") == "Dolphin Island"
    assert matching.clean_title("Imperial Earth 1") == "Imperial Earth"
    assert matching.clean_title("Book 2 - Rama II") == "Rama II"
    assert matching.clean_title("Catch-22") == "Catch-22"
    # Audible's titles keep their numbers: one Apollo isn't another.
    assert matching.clean_title("Apollo 13", track=False) == "Apollo 13"
    apollo = matching.score(book(title="Apollo 11"), result(title="Apollo 13"))
    assert apollo["parts"]["title"] < 35


def test_a_book_named_like_its_files_still_scores_full_marks():
    dolphin = book(title="A.C. Clarke - Dolphin Island - 001", authors=("A.C. Clarke",), narrators=())
    scored = matching.score(dolphin, result(title="Dolphin Island", author="Arthur C. Clarke"))
    assert scored["parts"] == {"title": 35, "author": 25, "length": 25} and scored["score"] == 100
    # No author on the book: the name in front of the title still isn't the title.
    nameless = book(title="A.C. Clarke - Dolphin Island - 001", authors=(), narrators=())
    assert matching.score(nameless, result(title="Dolphin Island", author="Arthur C. Clarke"))["score"] == 100
    earth = book(title="Imperial Earth 1", authors=("Arthur C. Clarke",), narrators=())
    assert matching.score(earth, result(title="Imperial Earth", author="Arthur C. Clarke"))["score"] == 100


def test_what_the_book_doesnt_know_is_left_out():
    no_narrator = matching.score(book(narrators=()), result())
    assert no_narrator["score"] == 100 and "narrator" not in no_narrator["parts"]
    only_title = matching.score(book(authors=(), narrators=(), duration=0), result())
    assert only_title["known"] == 35
    best, why = matching.pick([only_title], 85)
    assert best is None and "too little" in why


def test_the_best_must_be_clearly_ahead():
    one = {**matching.score(book(), result()), "asin": "B000000001"}
    close = {**matching.score(book(), result(title="The Lone Files")), "asin": "B000000002"}
    assert close["score"] >= one["score"] - 10
    best, why = matching.pick([one, close], 85)
    assert best is None and "score close" in why
    # The same recording listed twice by Audible isn't a reason to ask.
    twin = {**one, "asin": "B000000003"}
    assert matching.pick([one, twin], 85)[0] is one
    assert matching.pick([], 85) == (None, "Audible found nothing for this title and author.")
    low = {**one, "score": 80}
    assert "needs 85" in matching.pick([low], 85)[1]


# --- matching a book ----------------------------------------------------------------


@pytest.fixture
def solo(abs_server):
    """The one-file book with no ASIN and no cover."""
    return abs_server.library.add_book_without_chapters(asin=None, cover=False)


def test_match_now_fills_only_empty_fields_and_adds_chapters(root, abs_server, solo):
    r = root.post(f"/api/admin/matching/books/{solo}")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["outcome"] == "done"
    assert "B08G9PRS1K" in out["message"] and "Added 3 chapters" in out["message"]
    lib = abs_server.library
    # Searched by title and first author; ABS was told not to override.
    assert lib.book_searches[0]["title"] == "The Lone File" and lib.book_searches[0]["author"] == "Andy Weir"
    assert lib.match_calls[0]["body"] == {
        "provider": "audible",
        "asin": "B08G9PRS1K",
        "overrideDetails": False,
        "overrideCover": False,
    }
    md = lib.items[solo]["media"]["metadata"]
    assert md["asin"] == "B08G9PRS1K" and md["subtitle"] == "A Novel"
    assert md["description"] == "About The Lone File."  # not replaced
    assert lib.items[solo]["media"]["coverPath"]  # it had none
    assert [c["title"] for c in lib.items[solo]["media"]["chapters"]] == [
        "Opening Credits",
        "Chapter 1",
        "Chapter 2",
    ]
    page = root.get("/api/admin/matching").json()
    assert page["counts"] == {"matched": 1, "chapters": 1, "look": 0, "skipped": 0}
    kinds = [c["kind"] for c in page["history"]]
    assert sorted(kinds) == ["chapters", "match"]
    match = next(c for c in page["history"] if c["kind"] == "match")
    assert match["score"] == 100 and match["by"] == "Robin" and "ASIN" in match["summary"]


def test_nothing_to_do_says_so(root, abs_server):
    r = root.post(f"/api/admin/matching/books/{PHM}")
    assert r.status_code == 200
    # PHM has no ASIN in the fake, and Audible finds nothing for it.
    assert r.json()["outcome"] == "look"
    abs_server.library.items[PHM]["media"]["metadata"]["asin"] = "B000PHM001"
    r = root.post(f"/api/admin/matching/books/{PHM}").json()
    assert r["outcome"] == "nothing" and "2 chapters" in r["message"]
    assert root.get("/api/admin/matching").json()["counts"]["look"] == 0


def test_undo_puts_back_what_matching_filled(root, abs_server, solo):
    root.post(f"/api/admin/matching/books/{solo}")
    history = root.get("/api/admin/matching").json()["history"]
    by_kind = {c["kind"]: c["id"] for c in history}
    lib = abs_server.library

    r = root.post(f"/api/admin/matching/changes/{by_kind['chapters']}/undo")
    assert r.status_code == 200, r.text
    assert lib.items[solo]["media"]["chapters"] == []

    r = root.post(f"/api/admin/matching/changes/{by_kind['match']}/undo")
    assert r.status_code == 200, r.text
    md = lib.items[solo]["media"]["metadata"]
    assert md["asin"] is None and md["subtitle"] is None
    assert md["description"] == "About The Lone File."
    assert lib.items[solo]["media"]["coverPath"] is None and lib.covers_removed == [solo]
    page = r.json()
    assert page["counts"]["matched"] == 0 and page["counts"]["chapters"] == 0
    assert all(c["undone_by"] == "Robin" for c in page["history"])
    # Matching leaves an undone book alone until an admin says otherwise.
    assert [b["item_id"] for b in page["skipped"]] == [solo]
    assert root.post(f"/api/admin/matching/changes/{by_kind['match']}/undo").status_code == 409


def test_undo_leaves_what_was_changed_since(root, abs_server, solo):
    root.post(f"/api/admin/matching/books/{solo}")
    lib = abs_server.library
    lib.items[solo]["media"]["metadata"]["subtitle"] = "Typed by hand"
    match = next(c for c in root.get("/api/admin/matching").json()["history"] if c["kind"] == "match")
    r = root.post(f"/api/admin/matching/changes/{match['id']}/undo").json()
    assert "subtitle" in r["message"]
    md = lib.items[solo]["media"]["metadata"]
    assert md["subtitle"] == "Typed by hand" and md["asin"] is None
    # Chapters changed since aren't undone.
    chapters = next(c for c in r["history"] if c["kind"] == "chapters")
    lib.items[solo]["media"]["chapters"][1]["title"] = "Renamed"
    r = root.post(f"/api/admin/matching/changes/{chapters['id']}/undo")
    assert r.status_code == 409 and "changed after" in r.json()["detail"]


def test_unclear_books_wait_for_a_look(root, abs_server, solo):
    lib = abs_server.library
    lib.book_search = [r for r in lib.book_search if r["asin"] != "B08G9PRS1K"]
    lib.book_search.append({**lib.book_search[1], "asin": "B0OTHER456", "narrator": "Ray Porter"})
    r = root.post(f"/api/admin/matching/books/{solo}").json()
    assert r["outcome"] == "look" and "Needs a look" in r["message"]
    assert lib.match_calls == []
    page = root.get("/api/admin/matching").json()
    [look] = page["look"]
    assert look["kind"] == "match" and look["item_id"] == solo
    assert look["book"]["title"] == "The Lone File" and look["book"]["narrator"] == "Ray Porter"
    assert [x["asin"] for x in look["results"]][0] == "B0OTHER456"
    assert all("score" in x and "parts" in x and "known" not in x for x in look["results"])

    r = root.post(f"/api/admin/matching/books/{solo}/use", json={"asin": "b0other456"})
    assert r.status_code == 200, r.text
    assert lib.items[solo]["media"]["metadata"]["asin"] == "B0OTHER456"
    # Matched; Audible has no chapters for that ASIN, so those need a look now.
    assert r.json()["outcome"] == "look"
    [look] = root.get("/api/admin/matching").json()["look"]
    assert look["kind"] == "chapters" and look["chapters"]["asin"] == "B0OTHER456"
    match = root.get("/api/admin/matching").json()["history"][0]
    assert match["score"] == 75 and match["by"] == "Robin"
    # A book with an ASIN can't be matched again this way.
    assert root.post(f"/api/admin/matching/books/{solo}/use", json={"asin": "B0OTHER456"}).status_code == 409


def test_audible_is_asked_again_with_the_family_name(root, abs_server, solo):
    """Audible's search doesn't know "A.C. Clarke" is "Arthur C. Clarke", and
    doesn't find "A.C. Clarke - Dolphin Island - 001" at all."""
    lib = abs_server.library
    meta = lib.items[solo]["media"]["metadata"]
    meta["title"] = "A.C. Clarke - Dolphin Island - 001"
    meta["authors"] = [{"id": "a-clarke", "name": "A.C. Clarke"}]
    lib.book_search = [
        {**r, "title": "Dolphin Island", "author": "Arthur C. Clarke"}
        for r in lib.book_search
        if r["asin"] == "B08G9PRS1K" and r.get("narrator")
    ]
    lib.book_search_strict = True
    r = root.post(f"/api/admin/matching/books/{solo}").json()
    assert r["outcome"] == "done" and "B08G9PRS1K, score 100" in r["message"], r
    asked = [(q["title"], q["author"]) for q in lib.book_searches]
    assert asked == [
        ("A.C. Clarke - Dolphin Island - 001", "A.C. Clarke"),
        ("Dolphin Island", "A.C. Clarke"),
        ("Dolphin Island", "clarke"),
    ]
    assert lib.items[solo]["media"]["metadata"]["asin"] == "B08G9PRS1K"


def test_a_good_first_answer_is_enough(root, abs_server, solo):
    root.post(f"/api/admin/matching/books/{solo}")
    assert len(abs_server.library.book_searches) == 1


def test_search_again_with_other_words(root, abs_server, solo):
    r = root.get(f"/api/admin/matching/books/{solo}/search", params={"title": "Lone File", "author": ""})
    assert r.status_code == 200, r.text
    assert r.json()["results"][0]["asin"] == "B08G9PRS1K"
    assert abs_server.library.book_searches[-1]["title"] == "Lone File"
    assert abs_server.library.match_calls == []  # nothing saved


def test_none_of_these_skips_the_book(root, abs_server, solo):
    abs_server.library.book_search = []
    root.post(f"/api/admin/matching/books/{solo}")
    r = root.post(f"/api/admin/matching/books/{solo}/skip")
    assert r.status_code == 200
    page = r.json()
    assert page["look"] == [] and page["skipped"][0]["skipped_by"] == "Robin"
    with SessionLocal() as db, admin_client(abs_server) as abs_:
        assert matching.process(db, abs_, solo)["outcome"] == "skip"
    assert root.delete(f"/api/admin/matching/books/{solo}/skip").json()["skipped"] == []
    assert root.post(f"/api/admin/matching/books/{solo}/skip").status_code == 404


def test_chapters_far_off_wait_for_a_look_and_find_chapters_settles_it(root, abs_server):
    solo = abs_server.library.add_book_without_chapters(duration=3_900.0)
    r = root.post(f"/api/admin/matching/books/{solo}").json()
    assert r["outcome"] == "look" and "longer than Audible's recording" in r["message"]
    assert abs_server.library.chapter_saves == []
    [look] = root.get("/api/admin/matching").json()["look"]
    assert look["kind"] == "chapters" and look["chapters"]["asin"] == "B08G9PRS1K"
    assert look["chapters"]["found"] == 3 and look["chapters"]["percent_off"] > 1
    # Saved on Find chapters instead: the look is settled.
    r = root.post(f"/api/admin/chapters/{solo}", json={"asin": "B08G9PRS1K", "count": 3})
    assert r.status_code == 200, r.text
    assert root.get("/api/admin/matching").json()["look"] == []


def test_the_switches(root, abs_server, solo):
    page = root.get("/api/admin/matching").json()
    assert page["settings"] == {"auto": True, "chapters": True, "threshold": 85}
    r = root.put("/api/admin/matching/settings", json={"auto": False, "threshold": 90})
    assert r.json()["settings"] == {"auto": False, "chapters": True, "threshold": 90}
    assert root.put("/api/admin/matching/settings", json={"threshold": 50}).status_code == 422
    # Switched off: the queue leaves the book alone...
    with SessionLocal() as db, admin_client(abs_server) as abs_:
        assert matching.process(db, abs_, solo)["outcome"] == "nothing"
    assert abs_server.library.book_searches == []
    # ...but Match now still matches it.
    assert root.post(f"/api/admin/matching/books/{solo}").json()["outcome"] == "done"


def test_when_audible_doesnt_answer(root, abs_server, solo):
    abs_server.library.book_search_fails = True
    with SessionLocal() as db, admin_client(abs_server) as abs_, pytest.raises(matching.AudibleDown):
        matching.process(db, abs_, solo)
    r = root.post(f"/api/admin/matching/books/{solo}")
    assert r.status_code == 502 and "Audible" in r.json()["detail"]
    assert root.get("/api/admin/matching").json()["look"] == []


def test_a_different_book_from_abs_is_put_back(root, abs_server, solo):
    lib = abs_server.library
    lib.match_gives = {"B08G9PRS1K": "B0OTHER123"}
    r = root.post(f"/api/admin/matching/books/{solo}").json()
    assert r["outcome"] == "look" and "different book" in r["message"]
    md = lib.items[solo]["media"]["metadata"]
    assert md["asin"] is None and md["subtitle"] is None
    assert lib.items[solo]["media"]["coverPath"] is None
    assert root.get("/api/admin/matching").json()["history"] == []


def test_abs_must_allow_changing_books(root, abs_server, solo):
    abs_server.library.can_update["u-root"] = False
    r = root.post(f"/api/admin/matching/books/{solo}")
    assert r.status_code == 403 and "Can Update" in r.json()["detail"]


def test_only_admins(kid, client, solo):
    for method, path in [
        ("get", "/api/admin/matching"),
        ("put", "/api/admin/matching/settings"),
        ("post", "/api/admin/matching/run"),
        ("post", "/api/admin/matching/retry"),
        ("post", f"/api/admin/matching/books/{solo}"),
        ("post", f"/api/admin/matching/books/{solo}/skip"),
        ("post", "/api/admin/matching/changes/1/undo"),
    ]:
        kw = {"json": {}} if method in ("put", "post") else {}
        assert getattr(kid, method)(path, **kw).status_code == 403, path
        assert getattr(client, method)(path, **kw).status_code == 401, path


# --- the lists the queue works from ------------------------------------------------


def admin_client(abs_server) -> AbsClient:
    return AbsClient(
        settings.abs_url, access_token=abs_server.api_key("u-root"), transport=abs_server.transport
    )


def test_the_backlog_and_books_added_since(abs_server):
    lib = abs_server.library
    lib.add_book_without_chapters(asin=None)
    newer = lib.add_book_without_chapters(item_id="item-new", added_at=1_766_000_000_000)
    lib.items[ARMADA]["media"]["metadata"]["asin"] = "B000ARMADA"
    with SessionLocal() as db, admin_client(abs_server) as abs_:
        ids, newest = matching.backlog(abs_, db)
        # Newest first; Armada has an ASIN and chapters; ebooks aren't audiobooks.
        assert ids == [newer, PHM, SOLO] and newest == 1_766_000_000_000
        assert matching.added_since(abs_, db, 1_765_000_000_000) == ([newer], 1_766_000_000_000)
        assert matching.added_since(abs_, db, 1_766_000_000_000) == ([], 1_766_000_000_000)
        assert lib.params["/api/libraries/lib-audio/items"]["sort"] == "addedAt"
        matching.put_settings(db, by="test", auto=False)
        # Without auto-match, only books with an ASIN and no chapters.
        assert matching.backlog(abs_, db)[0] == [newer]
