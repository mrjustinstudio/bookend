"""Age ratings: each person's highest rating, what the sources say, and the
admin Ratings page (services/ratings.py, services/rating_lookups.py)."""

from __future__ import annotations

import pytest

from bookend.db import SessionLocal
from bookend.models import Account, TitleRating
from bookend.services import everything, limits, rating_lookups, ratings

from .fake_kavita import AKIRA, SAGA
from .fake_kavita import KEY as KAVITA_KEY
from .fake_library import ARMADA, AUDIO, PHM

RULES = ratings.clean_rules(ratings.DEFAULT_RULES)


@pytest.fixture(autouse=True)
def _fresh():
    limits.forget()
    everything.forget()
    yield
    limits.forget()


def highest(username: str, rating: str | None, **more):
    with SessionLocal() as db:
        a = db.query(Account).filter_by(username=username).one()
        a.max_rating = rating
        for k, v in more.items():
            setattr(a, k, v)
        db.commit()
    everything.forget()


def show_unrated(c, **areas):
    r = c.put("/api/admin/ratings/standards", json={"unrated": {"books": False, **areas}})
    assert r.status_code == 200, r.text


def mark(abs_server, item_id: str, **metadata):
    abs_server.library.items[item_id]["media"]["metadata"].update(metadata)
    everything.forget()


def titles(cards) -> set[str]:
    return {c["title"] for c in cards}


def admin_key(root, abs_server):
    r = root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")})
    assert r.status_code == 200, r.text


# --- the standards ---------------------------------------------------------------


def test_words_read_longest_phrase_first():
    assert ratings.words_say(["Young Adult"], RULES) == ("teen", ["Young Adult"])
    assert ratings.words_say(["Young Adult Fiction", "Erotica"], RULES)[0] == "adult"
    assert ratings.words_say(["Juvenile Fiction"], RULES)[0] == "kids"
    assert ratings.words_say(["Science Fiction", "Adulthood"], RULES) == (None, [])
    assert ratings.words_say(["Fiction, erotica, general"], RULES)[0] == "adult"


def test_the_strictest_source_wins_unless_set_by_hand():
    said = ratings.says({"abs_explicit": False, "abs_words": ["Young Adult"], "google": "MATURE"}, RULES)
    assert said["abs_explicit"]["rating"] is None
    assert said["abs_words"]["rating"] == "teen" and said["google"]["rating"] == "adult"
    assert ratings.decide(said, None) == {
        "rating": "adult",
        "by_hand": False,
        "from_sources": "adult",
        "disagree": True,
    }
    assert ratings.decide(said, "teen")["rating"] == "teen"
    assert ratings.decide({}, None)["rating"] is None
    assert ratings.says({"kavita": 9}, RULES)["kavita"] == {"said": "MA15+", "rating": "teen"}
    assert ratings.says({"kavita": 0}, RULES)["kavita"]["rating"] is None
    assert ratings.says({"navidrome": "explicit"}, RULES)["navidrome"]["rating"] == "teen"


def test_odd_standards_go_back_to_the_defaults():
    rules = ratings.clean_rules(
        {"kavita": {"8": "nonsense"}, "explicit": "teen", "words": {"kids": [" Kids!! "]}}
    )
    assert rules["kavita"]["8"] is None and rules["kavita"]["12"] == "adult"
    assert rules["explicit"] == "teen" and rules["google_mature"] == "adult"
    assert rules["words"]["kids"] == ["kids"]


# --- limits on books -------------------------------------------------------------


def test_no_highest_rating_sees_everything(kid):
    assert titles(kid.get(f"/api/libraries/{AUDIO}/items").json()["items"]) == {"Project Hail Mary", "Armada"}
    assert kid.get("/api/auth/status").json()["user"]["max_rating"] == "adult"


def test_unrated_books_are_hidden_until_an_admin_shows_them(root, kid, abs_server):
    highest("kid", "teen")
    assert kid.get(f"/api/libraries/{AUDIO}/items").json()["items"] == []
    assert kid.get(f"/api/items/{PHM}").status_code == 403
    assert kid.post(f"/api/items/{PHM}/play", json={}).status_code == 403
    show_unrated(root, books=True)
    assert titles(kid.get(f"/api/libraries/{AUDIO}/items").json()["items"]) == {"Project Hail Mary", "Armada"}
    # Admins have no highest rating, and see everything.
    mark(abs_server, ARMADA, explicit=True)
    assert "Armada" in titles(root.get(f"/api/libraries/{AUDIO}/items").json()["items"])


def test_a_book_above_their_highest_rating_is_hidden_everywhere(root, kid, abs_server):
    highest("kid", "teen")
    show_unrated(root, books=True)
    mark(abs_server, ARMADA, explicit=True)
    assert titles(kid.get(f"/api/libraries/{AUDIO}/items").json()["items"]) == {"Project Hail Mary"}
    assert titles(kid.get("/api/all").json()["items"]) == {"Project Hail Mary"}
    found = kid.get(f"/api/libraries/{AUDIO}/search", params={"q": "armada"}).json()
    assert found["books"] == []
    r = kid.get(f"/api/items/{ARMADA}")
    # It says why, never "not found" (DESIGN-RULES A3.7).
    assert r.status_code == 403 and r.json()["detail"] == "This title is above your profile's age rating."
    assert kid.get(f"/api/items/{ARMADA}/audio/0").status_code == 403
    # Genres count too: a Young Adult book is fine for teens, not for kids.
    mark(abs_server, PHM, genres=["Young Adult"])
    assert kid.get(f"/api/items/{PHM}").status_code == 200
    highest("kid", "kids")
    assert kid.get(f"/api/items/{PHM}").status_code == 403


def test_set_by_hand_beats_the_sources(root, kid, abs_server):
    highest("kid", "kids")
    mark(abs_server, ARMADA, explicit=True)
    r = root.put(
        "/api/admin/ratings",
        json={"kind": "book", "items": [{"ref": ARMADA, "title": "Armada"}], "rating": "kids"},
    )
    assert r.status_code == 200 and r.json() == {"changed": 1}
    assert titles(kid.get(f"/api/libraries/{AUDIO}/items").json()["items"]) == {"Armada"}
    # Back to what the sources say.
    root.put("/api/admin/ratings", json={"kind": "book", "items": [{"ref": ARMADA}], "rating": None})
    assert kid.get(f"/api/libraries/{AUDIO}/items").json()["items"] == []


def test_the_users_page_sets_the_highest_rating(root, kid, abs_server):
    admin_key(root, abs_server)
    people = {p["username"]: p for p in root.get("/api/admin/users").json()["users"]}
    assert people["kid"]["max_rating"] == "adult"
    r = root.patch("/api/admin/users/u-kid", json={"max_rating": "teen"})
    assert r.status_code == 200 and r.json()["max_rating"] == "teen", r.text
    assert kid.get("/api/auth/status").json()["user"]["max_rating"] == "teen"
    with SessionLocal() as db:
        assert db.query(Account).filter_by(username="kid").one().max_rating == "teen"
    root.patch("/api/admin/users/u-kid", json={"max_rating": "adult"})
    with SessionLocal() as db:
        assert db.query(Account).filter_by(username="kid").one().max_rating is None
    assert root.patch("/api/admin/users/u-kid", json={"max_rating": "pg"}).status_code == 422
    r = root.post(
        "/api/admin/users",
        json={"username": "nana", "password": "nana password 1", "max_rating": "kids"},
    )
    assert r.status_code == 200 and r.json()["max_rating"] == "kids", r.text


# --- comics ------------------------------------------------------------------------


def read_kavita(kavita_server):
    from bookend.services.kavita import KavitaClient

    with (
        SessionLocal() as db,
        KavitaClient("http://kavita.test", KAVITA_KEY, transport=kavita_server.transport) as k,
    ):
        return rating_lookups.read_kavita(db, k)


def test_comics_follow_kavitas_age_rating(root, kid, kavita_server, app):
    assert root.put("/api/admin/connections/kavita", json={"key": KAVITA_KEY}).status_code == 200
    highest("kid", "teen", comics=True)
    assert read_kavita(kavita_server) == 2  # Saga is R18+, Akira is Teen
    with SessionLocal() as db:
        assert ratings.stored_sources(db.get(TitleRating, ("comic", str(SAGA)))) == {"kavita": 12}
    series = kid.get("/api/comics/libraries/1/series").json()["items"]
    assert [s["name"] for s in series] == []  # Saga: too old; nothing else in Comics
    assert [s["name"] for s in kid.get("/api/comics/libraries/2/series").json()["items"]] == ["AKIRA"]
    assert kid.get(f"/api/comics/series/{SAGA}").status_code == 403
    assert kid.get(f"/api/comics/series/{AKIRA}").status_code == 200
    saga_chapter = kavita_server.volumes[SAGA][0]["chapters"][0]["id"]
    assert kid.get(f"/api/comics/chapters/{saga_chapter}").status_code == 403
    assert kid.get(f"/api/comics/chapters/{saga_chapter}/pages/0").status_code == 403
    assert [s["id"] for s in kid.get("/api/comics/search", params={"q": "a"}).json()] == [AKIRA]
    # Root has no highest rating.
    assert root.get(f"/api/comics/series/{SAGA}").status_code == 200


# --- the Ratings page --------------------------------------------------------------


def test_the_ratings_page_shows_what_each_source_says(root, kid, abs_server):
    mark(abs_server, ARMADA, explicit=True, genres=["Young Adult"])
    page = root.get("/api/admin/ratings", params={"kind": "book"}).json()
    armada = next(r for r in page["items"] if r["ref"] == ARMADA)
    assert armada["rating"] == "adult" and armada["disagree"] is True
    assert {s["source"]: s["rating"] for s in armada["sources"]} == {
        "abs_explicit": "adult",
        "abs_words": "teen",
    }
    assert page["counts"]["disagree"] == 1 and page["counts"]["unrated"] == page["counts"]["all"] - 1
    disagree = root.get("/api/admin/ratings", params={"show": "disagree"}).json()
    assert [r["ref"] for r in disagree["items"]] == [ARMADA]
    found = root.get("/api/admin/ratings", params={"q": "hail"}).json()
    assert [r["ref"] for r in found["items"]] == [PHM]
    # Set many at once.
    many = [{"ref": PHM, "title": "Project Hail Mary"}, {"ref": ARMADA, "title": "Armada"}]
    assert root.put("/api/admin/ratings", json={"kind": "book", "items": many, "rating": "teen"}).json() == {
        "changed": 2
    }
    by_hand = root.get("/api/admin/ratings", params={"show": "by_hand"}).json()
    assert {r["ref"] for r in by_hand["items"]} == {PHM, ARMADA}
    assert all(r["set_by"] == "Robin" and r["rating"] == "teen" for r in by_hand["items"])
    # Admins only.
    assert kid.get("/api/admin/ratings").status_code == 403
    assert kid.put("/api/admin/ratings/standards", json={"unrated": {"books": True}}).status_code == 403


def test_the_standards_can_change(root, kid, abs_server):
    out = root.get("/api/admin/ratings/standards").json()
    assert out["rules"]["kavita"]["8"] == "teen" and out["unrated"] == {
        "books": False,
        "podcasts": False,
        "comics": False,
        "music": False,
    }
    assert out["kavita_names"]["9"] == "MA15+" and out["google_connected"] is False
    rules = out["rules"] | {"explicit": "teen"}
    assert (
        root.put("/api/admin/ratings/standards", json={"rules": rules}).json()["rules"]["explicit"] == "teen"
    )
    highest("kid", "teen")
    mark(abs_server, ARMADA, explicit=True)
    assert kid.get(f"/api/items/{ARMADA}").status_code == 200  # explicit now means Teen


# --- looking up ----------------------------------------------------------------------


def test_open_library_subjects_rate_books(root, kid, abs_server, no_open_library):
    admin_key(root, abs_server)
    abs_server.library.items[PHM]["media"]["metadata"]["isbn"] = "9780593135204"
    no_open_library.works["/works/OL1W"] = {
        "title": "Project Hail Mary",
        "author_name": ["Andy Weir"],
        "isbn": ["9780593135204"],
        "subject": ["Science fiction", "Juvenile fiction"],
    }
    with SessionLocal() as db:
        out = rating_lookups.run(db, abs_transport=abs_server.transport, pause=0)
    assert out["asked"] >= 1 and out["found"] >= 1
    with SessionLocal() as db:
        row = db.get(TitleRating, ("book", PHM))
        assert ratings.stored_sources(row)["openlibrary"] == ["Science fiction", "Juvenile fiction"]
        assert row.looked_at and not row.look_failed
    highest("kid", "kids")
    assert titles(kid.get(f"/api/libraries/{AUDIO}/items").json()["items"]) == {"Project Hail Mary"}
    # Asked once, not again on the next run.
    asked = len(no_open_library.asked)
    with SessionLocal() as db:
        rating_lookups.run(db, abs_transport=abs_server.transport, pause=0)
    assert len(no_open_library.asked) == asked


def test_a_lookup_that_fails_is_tried_again_later(root, abs_server, no_open_library):
    admin_key(root, abs_server)
    no_open_library.down = True
    with SessionLocal() as db:
        out = rating_lookups.run(db, abs_transport=abs_server.transport, pause=0)
    assert out["failed"] == out["asked"] > 0
    with SessionLocal() as db:
        row = db.get(TitleRating, ("book", PHM))
        assert row.look_failed and rating_lookups.due(row, row.looked_at + 3601)
        assert not rating_lookups.due(row, row.looked_at + 60)


def test_google_books_rates_books_once_its_key_is_added(root, kid, abs_server, monkeypatch):
    import httpx

    asked = []

    def google(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        asked.append(params)
        if params.get("key") != "google key 123":
            return httpx.Response(400, json={"error": {"message": "API key not valid."}})
        if "Armada" in params["q"]:
            info = {"title": "Armada", "authors": ["Ernest Cline"], "maturityRating": "MATURE"}
            return httpx.Response(200, json={"items": [{"volumeInfo": info}]})
        return httpx.Response(200, json={"totalItems": 0})

    monkeypatch.setattr(rating_lookups, "google_transport", httpx.MockTransport(google))
    r = root.put("/api/admin/connections/google_books", json={"key": "wrong key 99"})
    assert r.status_code == 422 and "turned this key down" in r.json()["detail"]
    r = root.put("/api/admin/connections/google_books", json={"key": "google key 123"})
    assert r.status_code == 200 and r.json()["google_books"]["ok"] is True
    assert root.get("/api/admin/ratings/standards").json()["google_connected"] is True
    admin_key(root, abs_server)
    with SessionLocal() as db:
        rating_lookups.run(db, abs_transport=abs_server.transport, pause=0)
        assert ratings.stored_sources(db.get(TitleRating, ("book", ARMADA)))["google"] == "MATURE"
    page = root.get("/api/admin/ratings", params={"show": "adult"}).json()
    assert [r["ref"] for r in page["items"]] == [ARMADA]
    assert page["items"][0]["sources"][-1] == {
        "source": "google",
        "name": "Google Books",
        "said": "Mature",
        "rating": "adult",
    }
    highest("kid", "teen")
    show_unrated(root, books=True)
    assert titles(kid.get(f"/api/libraries/{AUDIO}/items").json()["items"]) == {"Project Hail Mary"}
    # The key never reaches the person's browser.
    assert "google key 123" not in root.get("/api/admin/connections").text


def test_a_reading_order_above_the_rating_says_so(root, kid, kavita_server):
    from .test_comic_orders import add_reading_order

    assert root.put("/api/admin/connections/kavita", json={"key": KAVITA_KEY}).status_code == 200
    add_reading_order(kavita_server)
    order = next(c for c in root.get("/api/all?limit=200").json()["items"] if c.get("order"))
    highest("kid", "kids", comics=True)
    # Its issues have no rating, which a Kids profile doesn't see: "above
    # your rating", never "not found".
    r = kid.get(f"/api/comics/series/{order['id']}")
    assert r.status_code == 403 and r.json()["detail"] == limits.ABOVE_RATING
    assert kid.get("/api/comics/series/order-0123456789ab").status_code == 404
