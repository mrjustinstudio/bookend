"""Collections: shared ones in Audiobookshelf (one per library, shown as one),
everyone's own ones, automatic ones (rules), and Kavita's comic collections."""

import json

import httpx

from bookend.services import collections, collector

from .fake_kavita import AKIRA, KEY, SAGA
from .fake_library import ARMADA, AUDIO, EBOOKS, PHM, RAMA, RAMA2, _book


def admin_key(root, abs_server):
    r = root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")})
    assert r.status_code == 200, r.text


def phm_ebook(abs_server):
    """Project Hail Mary as an ebook too, so the book has two copies."""
    abs_server.library.items["item-phm-ebook"] = _book(
        "item-phm-ebook", EBOOKS, "Project Hail Mary", ("author-weir", "Andy Weir"), tracks=0, ebook="epub"
    )


def test_admins_make_a_shared_collection_across_libraries(root, kid, abs_server):
    phm_ebook(abs_server)
    r = root.post(
        "/api/collections/shared",
        json={"name": "Space", "description": "Up there.", "items": [PHM, RAMA]},
    )
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    made = abs_server.library.collections
    # One collection per library; the ebook copy of Project Hail Mary went in too.
    assert sorted((c["libraryId"], tuple(c["books"])) for c in made.values()) == [
        (AUDIO, (PHM,)),
        (EBOOKS, ("item-phm-ebook", RAMA)),
    ]
    listed = root.get("/api/collections").json()
    assert listed["can_share"] is True
    assert [(c["name"], c["count"], c["kind"]) for c in listed["shared"]] == [("Space", 2, "shared")]
    page = root.get(f"/api/collections/shared/{cid}").json()
    assert [c["title"] for c in page["items"]] == ["Project Hail Mary", "Rendezvous with Rama"]
    assert page["items"][0]["formats"] == ["audiobook", "ebook"]
    # The kid sees only the Audiobooks library's half.
    kid_view = kid.get("/api/collections").json()
    assert kid_view["can_share"] is False
    assert [(c["name"], c["count"]) for c in kid_view["shared"]] == [("Space", 1)]
    assert kid.post("/api/collections/shared", json={"name": "Mine", "items": [PHM]}).status_code == 403
    # Names are one per collection.
    assert root.post("/api/collections/shared", json={"name": "space", "items": [ARMADA]}).status_code == 409


def test_admins_change_shared_collections(root, abs_server):
    cid = root.post("/api/collections/shared", json={"name": "Space", "items": [PHM]}).json()["id"]
    # Adding a book from another library makes that library's part.
    assert root.post(f"/api/collections/shared/{cid}/items", json={"item_id": RAMA}).status_code == 200
    assert root.post(f"/api/collections/shared/{cid}/items", json={"item_id": ARMADA}).status_code == 200
    page = root.get(f"/api/collections/shared/{cid}").json()
    assert {c["id"] for c in page["items"]} == {PHM, RAMA, ARMADA}
    # Reorder, rename.
    r = root.patch(
        f"/api/collections/shared/{cid}",
        json={"name": "Space books", "description": "Far.", "order": [ARMADA, PHM, RAMA]},
    )
    assert r.status_code == 200, r.text
    audio = next(c for c in abs_server.library.collections.values() if c["libraryId"] == AUDIO)
    assert audio["books"] == [ARMADA, PHM] and audio["name"] == "Space books"
    assert all(c["name"] == "Space books" for c in abs_server.library.collections.values())
    # Taking the ebook library's only book out removes that library's part.
    assert root.delete(f"/api/collections/shared/{cid}/items/{RAMA}").status_code == 200
    assert [c["libraryId"] for c in abs_server.library.collections.values()] == [AUDIO]
    assert root.delete(f"/api/collections/shared/{cid}").status_code == 200
    assert abs_server.library.collections == {}
    assert root.get(f"/api/collections/shared/{cid}").status_code == 404


def test_everyone_keeps_their_own_collections(app, root, kid, abs_server):
    r = kid.post("/api/collections/mine", json={"name": "Bedtime", "items": [{"id": PHM}]})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert kid.post(f"/api/collections/mine/{cid}/items", json={"id": ARMADA}).status_code == 200
    assert kid.post(f"/api/collections/mine/{cid}/items", json={"id": ARMADA}).status_code == 200  # once
    # A book the kid can't see can't go in.
    assert kid.post(f"/api/collections/mine/{cid}/items", json={"id": RAMA}).status_code == 404
    page = kid.get(f"/api/collections/mine/{cid}").json()
    assert [c["id"] for c in page["items"]] == [PHM, ARMADA]
    assert (
        kid.patch(f"/api/collections/mine/{cid}", json={"order": [{"id": ARMADA}, {"id": PHM}]}).status_code
        == 200
    )
    assert [c["id"] for c in kid.get(f"/api/collections/mine/{cid}").json()["items"]] == [ARMADA, PHM]
    listed = kid.get("/api/collections").json()
    assert [(c["name"], c["count"], c["kind"]) for c in listed["mine"]] == [("Bedtime", 2, "mine")]
    # Only its owner sees it.
    assert root.get("/api/collections").json()["mine"] == []
    assert root.get(f"/api/collections/mine/{cid}").status_code == 404
    assert root.delete(f"/api/collections/mine/{cid}").status_code == 404
    # Which collections hold a book.
    held = kid.get(f"/api/items/{PHM}/collections").json()
    assert held == {"mine": [{"id": cid, "name": "Bedtime", "has": True}]}
    assert kid.delete(f"/api/collections/mine/{cid}/items/abs/{PHM}").status_code == 200
    assert kid.get(f"/api/items/{PHM}/collections").json()["mine"][0]["has"] is False
    assert kid.patch(f"/api/collections/mine/{cid}", json={"name": "Night"}).status_code == 200
    assert kid.delete(f"/api/collections/mine/{cid}").status_code == 200
    assert kid.get("/api/collections").json()["mine"] == []


def test_comics_go_in_personal_collections_and_kavita_collections_show(root, kavita_server):
    assert root.put("/api/admin/connections/kavita", json={"key": KEY}).status_code == 200
    cid = root.post("/api/collections/mine", json={"name": "Mixed"}).json()["id"]
    assert (
        root.post(
            f"/api/collections/mine/{cid}/items", json={"id": str(SAGA), "source": "kavita"}
        ).status_code
        == 200
    )
    assert root.post(f"/api/collections/mine/{cid}/items", json={"id": PHM}).status_code == 200
    page = root.get(f"/api/collections/mine/{cid}").json()
    assert [(c["title"], c.get("source")) for c in page["items"]] == [
        ("Saga", "kavita"),
        ("Project Hail Mary", None),
    ]
    found = root.get("/api/comics/collections").json()
    assert found == [
        {
            "id": "5",
            "name": "Space Comics",
            "description": "Stars.",
            "count": 2,
            "cover": "/api/comics/collections/5/cover",
            "kind": "comics",
        }
    ]
    one = root.get("/api/comics/collections/5").json()
    assert [c["id"] for c in one["items"]] == [str(SAGA), str(AKIRA)]
    assert root.get("/api/comics/collections/5/cover").content == b"cover"
    assert root.get("/api/comics/collections/9").status_code == 404


def test_rule_facts_and_matching():
    assert collections.series_of("Rama #2, The Expanse #4.5, Loose") == [
        ("Rama", 2.0),
        ("The Expanse", 4.5),
        ("Loose", None),
    ]
    books = [
        {
            **collections.facts(
                {
                    "id": "a",
                    "media": {
                        "metadata": {
                            "title": "B",
                            "authorName": "X Y",
                            "publishedYear": "2001",
                            "genres": ["Sci-Fi"],
                        },
                        "duration": 7200,
                        "numAudioFiles": 1,
                    },
                }
            ),
            "library_id": "L",
        },
        {
            **collections.facts(
                {
                    "id": "b",
                    "media": {
                        "metadata": {
                            "title": "A",
                            "authorName": "X Y",
                            "publishedYear": "1990",
                            "genres": ["Fantasy"],
                            "seriesName": "S #2",
                        },
                        "tags": ["kids"],
                    },
                }
            ),
            "library_id": "L",
        },
        {
            **collections.facts(
                {
                    "id": "c",
                    "media": {
                        "metadata": {
                            "title": "C",
                            "authorName": "Z",
                            "seriesName": "S #1",
                            "isbn": "0-306-40615-2",
                        }
                    },
                }
            ),
            "library_id": "L",
        },
    ]
    ids = lambda picked: [b["id"] for b in picked]  # noqa: E731
    assert ids(collections.matches("series", {"value": "s"}, books)) == ["c", "b"]
    assert ids(collections.matches("author", {"value": "x y"}, books)) == ["b", "a"]
    assert ids(collections.matches("genre", {"values": ["sci-fi", "fantasy"]}, books)) == ["b", "a"]
    assert ids(collections.matches("genre", {"values": ["sci-fi", "fantasy"], "match": "all"}, books)) == []
    assert ids(collections.matches("tag", {"values": ["Kids"]}, books)) == ["b"]
    smart = {
        "conditions": [
            {"field": "year", "op": "under", "value": "2000"},
            {"field": "format", "value": "audiobook"},
        ],
        "match": "any",
    }
    assert ids(collections.matches("smart", smart, books)) == ["b", "a"]
    smart = {"conditions": [{"field": "hours", "op": "over", "value": "1"}]}
    assert ids(collections.matches("smart", smart, books)) == ["a"]
    wanted = [{"title": "Nope", "author": "N"}, {"isbn13": "9780306406157"}, {"title": "A", "author": "Y, X"}]
    assert ids(collections.matches("list", {"list_id": 1}, books, wanted=wanted)) == ["c", "b"]


def bindarr_site(app, lists, items):
    asked = []

    def handle(request):
        asked.append(request.url.path)
        if request.headers.get("x-api-key") != "bindarrKey123":
            return httpx.Response(401)
        if request.url.path == "/api/import-lists":
            return httpx.Response(200, json=lists)
        lid = int(request.url.path.split("/")[3])
        return httpx.Response(200, json=items.get(lid, []))

    app.state.bindarr_transport = httpx.MockTransport(handle)
    return asked


def test_automatic_collections_keep_abs_collections_up_to_date(app, root, abs_server, monkeypatch):
    # Without the admin key the rule is kept, and says why it hasn't run.
    r = root.post(
        "/api/admin/collection-rules", json={"name": "Rama", "kind": "series", "rule": {"value": "Rama"}}
    )
    assert r.status_code == 200, r.text
    assert "admin key" in r.json()["ran"]["problem"]
    admin_key(root, abs_server)
    rule_id = r.json()["id"]
    assert root.post(f"/api/admin/collection-rules/{rule_id}/run").json() == {"ran": 1, "problems": 0}
    made = list(abs_server.library.collections.values())
    assert [(c["libraryId"], c["name"], c["books"]) for c in made] == [(EBOOKS, "Rama", [RAMA, RAMA2])]
    rules = root.get("/api/admin/collection-rules").json()
    assert rules["lists"] is None  # Bindarr isn't connected
    assert [(x["name"], x["last_count"], x["collections"], x["last_error"]) for x in rules["rules"]] == [
        ("Rama", 2, 1, None)
    ]
    # Shown as automatic, and not offered for adding books by hand.
    listed = root.get("/api/collections").json()["shared"]
    assert [(c["name"], c["rule"]) for c in listed] == [("Rama", rule_id)]
    assert root.get(f"/api/items/{RAMA}/collections").json()["shared"] == []
    # A new book in the series joins on the next run, in order.
    abs_server.library.items["item-rama3"] = _book(
        "item-rama3",
        EBOOKS,
        "Rama Revealed",
        ("author-clarke", "Arthur C. Clarke"),
        tracks=0,
        ebook="epub",
        series={"id": "series-rama", "name": "Rama", "sequence": "1.5"},
    )
    assert root.post("/api/admin/collection-rules/run").json() == {"ran": 1, "problems": 0}
    assert made[0]["books"] == [RAMA, "item-rama3", RAMA2]
    # A changed rule changes the collection; nothing left in a library removes it there.
    r = root.patch(
        f"/api/admin/collection-rules/{rule_id}", json={"name": "Weir", "rule": {"value": "Nothing"}}
    )
    assert r.status_code == 200, r.text
    assert abs_server.library.collections == {}
    assert root.patch(f"/api/admin/collection-rules/{rule_id}", json={"rule": {}}).status_code == 400
    # Delete: its collections go unless kept.
    root.patch(f"/api/admin/collection-rules/{rule_id}", json={"rule": {"value": "Rama"}})
    assert len(abs_server.library.collections) == 1
    assert root.delete(f"/api/admin/collection-rules/{rule_id}?keep=true").status_code == 200
    assert len(abs_server.library.collections) == 1
    assert root.get("/api/collections").json()["shared"][0]["rule"] is None


def test_preview_and_bindarr_list_collections(app, root, abs_server, monkeypatch):
    from bookend.config import settings

    admin_key(root, abs_server)
    monkeypatch.setattr(settings, "bindarr_url", "http://bindarr.test")
    bindarr_site(
        app,
        [{"id": 3, "name": "Trending", "source": "hardcover"}],
        {
            3: [
                {"id": 2, "title": "Armada", "author": "Ernest Cline"},
                {"id": 1, "title": "Project Hail Mary", "author": "Andy Weir"},
            ]
        },
    )
    assert root.put("/api/admin/connections/bindarr", json={"key": "bindarrKey123"}).status_code == 200
    assert root.get("/api/admin/collection-rules").json()["lists"] == [
        {"id": 3, "name": "Trending", "source": "hardcover"}
    ]
    r = root.post(
        "/api/admin/collection-rules/preview", json={"name": "x", "kind": "list", "rule": {"list_id": 3}}
    )
    assert r.json() == {"count": 2, "titles": ["Project Hail Mary", "Armada"]}  # Bindarr's order
    r = root.post(
        "/api/admin/collection-rules/preview",
        json={"name": "x", "kind": "genre", "rule": {"values": ["Science Fiction"]}, "library_ids": [AUDIO]},
    )
    assert r.json()["count"] == 2
    assert (
        root.post(
            "/api/admin/collection-rules/preview",
            json={"name": "x", "kind": "smart", "rule": {"conditions": [{"field": "evil"}]}},
        ).status_code
        == 400
    )
    r = root.post(
        "/api/admin/collection-rules", json={"name": "Trending", "kind": "list", "rule": {"list_id": 3}}
    )
    assert r.json()["last_count"] == 2
    audio = next(c for c in abs_server.library.collections.values())
    assert audio["books"] == [PHM, ARMADA]
    assert (
        root.post(
            "/api/admin/collection-rules", json={"name": "trending", "kind": "author", "rule": {"value": "A"}}
        ).status_code
        == 409
    )


def test_the_collector_runs_when_books_arrive_and_daily(app, root, abs_server):
    admin_key(root, abs_server)
    root.post(
        "/api/admin/collection-rules", json={"name": "Rama", "kind": "series", "rule": {"value": "Rama"}}
    )
    job = collector.Collector(abs_transport=abs_server.transport)
    # The rule just ran, but not as the daily run: due.
    assert job.look() is True
    assert job.look() is False  # nothing new
    abs_server.library.items["item-rama3"] = {
        **_book(
            "item-rama3",
            EBOOKS,
            "Rama Revealed",
            ("author-clarke", "Arthur C. Clarke"),
            tracks=0,
            ebook="epub",
            series={"id": "series-rama", "name": "Rama", "sequence": "3"},
        ),
        "addedAt": 1_765_000_000_999,
    }
    assert job.look() is True  # a newer book
    rama = next(c for c in abs_server.library.collections.values())
    assert rama["books"][-1] == "item-rama3"
    assert job.look() is False
    assert job.look(poked=True) is True  # Audiobookshelf said books were added


def test_only_admins_touch_automatic_collections(kid):
    assert kid.get("/api/admin/collection-rules").status_code == 403
    assert kid.post("/api/admin/collection-rules/run").status_code == 403
    assert json.dumps(kid.get("/api/collections").json()["shared"]) == "[]"
