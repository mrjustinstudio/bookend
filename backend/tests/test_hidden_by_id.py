"""A profile with limits can't reach what's hidden from it by asking for its
id: covers, cover searches, problem reports, series and author pages, comic
covers, comic collections, reading orders and people's pictures (the
security and quality pass, ASVS 4.2 access by id)."""

from __future__ import annotations

import pytest

from bookend.services import everything, limits

from .fake_kavita import AKIRA, SAGA
from .fake_kavita import KEY as KAVITA_KEY
from .fake_library import ARMADA, AUDIO, EBOOKS, PHM, RAMA, RAMA2, RAMA_SERIES
from .test_ratings import highest, mark, show_unrated

ABOVE = "This title is above your profile's age rating."


@pytest.fixture(autouse=True)
def _fresh():
    limits.forget()
    everything.forget()
    yield
    limits.forget()


@pytest.fixture
def kids_armada_hidden(root, kid, abs_server):
    """kid has a Teen limit; Armada is marked explicit, Project Hail Mary isn't."""
    highest("kid", "teen")
    show_unrated(root, books=True)
    mark(abs_server, ARMADA, explicit=True)
    return kid


def test_a_hidden_books_cover_isnt_served_by_its_id(kids_armada_hidden, root):
    kid = kids_armada_hidden
    r = kid.get(f"/api/items/{ARMADA}/cover")
    assert r.status_code == 403 and r.json()["detail"] == ABOVE
    assert kid.get(f"/api/items/{PHM}/cover").status_code == 200
    assert root.get(f"/api/items/{ARMADA}/cover").status_code == 200  # admins see everything


def test_a_page_of_covers_costs_no_extra_reads(kids_armada_hidden, abs_server):
    kid = kids_armada_hidden
    shown = kid.get(f"/api/libraries/{AUDIO}/items").json()["items"]
    assert [c["id"] for c in shown] == [PHM]
    before = len(abs_server.calls_to(f"/api/items/{PHM}"))
    assert kid.get(f"/api/items/{PHM}/cover").status_code == 200
    assert len(abs_server.calls_to(f"/api/items/{PHM}")) == before


def test_cover_search_and_reports_dont_give_a_hidden_books_title(kids_armada_hidden):
    kid = kids_armada_hidden
    r = kid.get(f"/api/items/{ARMADA}/covers")
    assert r.status_code == 403 and "Armada" not in r.text
    r = kid.post(f"/api/items/{ARMADA}/reports", json={"kind": "wrong_cover", "note": ""})
    assert r.status_code == 403 and "Armada" not in r.text
    assert kid.get(f"/api/items/{ARMADA}/reports").json() == []
    r = kid.post(f"/api/items/{PHM}/reports", json={"kind": "wrong_cover", "note": ""})
    assert r.status_code == 200 and r.json()["title"] == "Project Hail Mary"


def test_series_and_author_pages_whose_books_are_all_hidden_arent_shown(kids_armada_hidden, root, abs_server):
    kid = kids_armada_hidden
    abs_server.library.access.pop("u-kid", None)  # kid may see the ebooks library too
    series = f"/api/libraries/{EBOOKS}/series/{RAMA_SERIES}"
    author = "/api/authors/author-clarke"
    assert kid.get(series).status_code == 200 and kid.get(author).status_code == 200
    mark(abs_server, RAMA, explicit=True)
    mark(abs_server, RAMA2, explicit=True)
    for path in (series, author):
        r = kid.get(path)
        assert r.status_code == 403 and r.json()["detail"] == ABOVE, path
        assert "Rama" not in r.text
        assert root.get(path).status_code == 200


@pytest.fixture
def kids_comics(root, kid, kavita_server):
    """kid reads comics with a Teen limit: Saga (R18+) is hidden, Akira isn't."""
    from .test_ratings import read_kavita

    assert root.put("/api/admin/connections/kavita", json={"key": KAVITA_KEY}).status_code == 200
    highest("kid", "teen", comics=True)
    read_kavita(kavita_server)
    return kid


def test_a_hidden_comics_covers_arent_served_by_their_ids(kids_comics, root, kavita_server):
    kid = kids_comics
    r = kid.get(f"/api/comics/series/{SAGA}/cover")
    assert r.status_code == 403 and r.json()["detail"] == ABOVE
    assert kid.get(f"/api/comics/series/{AKIRA}/cover").status_code == 200
    saga_chapter = kavita_server.volumes[SAGA][0]["chapters"][0]["id"]
    assert kid.get(f"/api/comics/chapters/{saga_chapter}/cover").status_code == 403
    akira_chapter = kavita_server.volumes[AKIRA][0]["chapters"][0]["id"]
    assert kid.get(f"/api/comics/chapters/{akira_chapter}/cover").status_code == 200
    assert root.get(f"/api/comics/series/{SAGA}/cover").status_code == 200
    # A guessed id that isn't there: no picture either way (unrated is hidden for Teen).
    assert kid.get("/api/comics/series/999999/cover").status_code in (403, 404)


def test_a_comic_collection_counts_and_pictures_only_what_they_may_read(kids_comics, root, kavita_server):
    kid = kids_comics
    everyone = root.get("/api/comics/collections").json()
    assert everyone[0]["count"] == 2 and everyone[0]["cover"] == "/api/comics/collections/5/cover"
    seen = kid.get("/api/comics/collections").json()
    assert seen[0]["count"] == 1 and seen[0]["cover"] == f"/api/comics/series/{AKIRA}/cover"
    kavita_server.calls.clear()
    assert kid.get("/api/comics/collections/5/cover").status_code == 200
    asked = [(p, q.get("seriesId")) for _, p, q in kavita_server.calls if p.startswith("/api/Image/")]
    assert asked == [("/api/Image/series-cover", str(AKIRA))]
    # Nothing in it they may read: it isn't there for them.
    kavita_server.collection_series_ids[5] = [SAGA]
    assert kid.get("/api/comics/collections").json() == []
    assert kid.get("/api/comics/collections/5").status_code == 404
    assert kid.get("/api/comics/collections/5/cover").status_code == 404
    assert root.get("/api/comics/collections/5/cover").status_code == 200


def test_a_reading_orders_card_pictures_and_counts_only_what_they_may_read(kids_comics, root, kavita_server):
    from .test_comic_orders import add_reading_order

    kid = kids_comics
    add_reading_order(kavita_server)
    order = next(c for c in root.get("/api/all?limit=200").json()["items"] if c.get("order"))
    first, *rest = order["series_ids"]
    # The first issue is too old for kid; the others are Teen.
    for sid in rest:
        kavita_server.age_ratings[sid] = 8
    kavita_server.age_ratings[first] = 12
    from .test_ratings import read_kavita

    read_kavita(kavita_server)
    everything.forget()
    card = next(c for c in kid.get("/api/all?limit=200").json()["items"] if c.get("order"))
    assert card["series_ids"] == rest and card["issues"] == len(rest)
    assert card["cover"] == f"/api/comics/series/{rest[0]}/cover"
    detail = kid.get(f"/api/comics/series/{order['id']}").json()
    assert detail["issues"] == len(rest) and detail["cover"] == f"/api/comics/series/{rest[0]}/cover"


def test_peoples_pictures_of_a_hidden_comic_arent_shown(kids_comics, root):
    from .test_pictures import jpeg, upload

    kid = kids_comics
    assert upload(root, f"kavita:{SAGA}", jpeg()).status_code == 200
    r = kid.get("/api/pictures", params={"target": f"kavita:{SAGA}"})
    assert r.status_code == 403 and r.json()["detail"] == ABOVE
    assert upload(kid, f"kavita:{SAGA}", jpeg()).status_code == 403
    assert kid.get("/api/pictures", params={"target": f"kavita:{AKIRA}"}).status_code == 200
