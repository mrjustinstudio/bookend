import base64
from urllib.parse import unquote

from bookend.services import library

from .fake_library import ARMADA, AUDIO, CLARKE, EBOOKS, PHM, RAMA, RAMA2, RAMA_SERIES, _book


def test_lists_book_libraries_only(root):
    libs = root.get("/api/libraries").json()
    assert [lib["name"] for lib in libs] == ["Audiobooks", "eBooks"]  # no podcasts


def test_people_only_see_their_libraries(kid):
    assert [lib["id"] for lib in kid.get("/api/libraries").json()] == [AUDIO]
    r = kid.get(f"/api/libraries/{EBOOKS}/items")
    assert r.status_code == 403
    assert r.json()["detail"] == "Audiobookshelf doesn't let you see that."
    assert kid.get(f"/api/items/{RAMA}").status_code == 403


def test_library_needs_sign_in(client):
    assert client.get("/api/libraries").status_code == 401
    assert client.get(f"/api/items/{PHM}/cover").status_code == 401


def test_items_are_cards_with_progress(root, abs_server):
    r = root.get(f"/api/libraries/{AUDIO}/items").json()
    assert r["total"] == 2
    phm = next(i for i in r["items"] if i["id"] == PHM)
    assert phm == {
        "id": PHM,
        "library_id": AUDIO,
        "title": "Project Hail Mary",
        "subtitle": None,
        "author": "Andy Weir",
        "narrator": "Ray Porter",
        "series": None,
        "duration": 58000.0,
        "has_audio": True,
        "ebook_format": None,
        "cover": f"/api/items/{PHM}/cover?v=1765000000111",
        "added_at": 1765000000000,
        "progress": {
            "fraction": 0.25,
            "current_time": 14500.0,
            "ebook_fraction": 0.0,
            "ebook_location": None,
            "finished": False,
            "last_update": 1765100000000,
        },
    }
    armada = next(i for i in r["items"] if i["id"] == ARMADA)
    assert armada["progress"] is None
    sent = abs_server.library.params[f"/api/libraries/{AUDIO}/items"]
    assert sent["minified"] == "1" and sent["sort"] == "media.metadata.title" and sent["desc"] == "0"


def test_items_sort_page_and_show(root, abs_server):
    r = root.get(f"/api/libraries/{AUDIO}/items", params={"limit": 1, "page": 1, "sort": "title"}).json()
    assert r["total"] == 2 and [i["title"] for i in r["items"]] == ["Project Hail Mary"]
    r = root.get(f"/api/libraries/{AUDIO}/items", params={"show": "in-progress"}).json()
    assert [i["id"] for i in r["items"]] == [PHM]
    sent = abs_server.library.params[f"/api/libraries/{AUDIO}/items"]
    group, value = sent["filter"].split(".", 1)
    assert group == "progress" and base64.b64decode(unquote(value)).decode() == "in-progress"
    r = root.get(f"/api/libraries/{AUDIO}/items", params={"show": "not-started"}).json()
    assert [i["id"] for i in r["items"]] == [ARMADA]
    root.get(f"/api/libraries/{AUDIO}/items", params={"sort": "added", "desc": True})
    sent = abs_server.library.params[f"/api/libraries/{AUDIO}/items"]
    assert sent["sort"] == "addedAt" and sent["desc"] == "1"


def test_missing_books_are_never_listed(root, abs_server):
    """A book whose folder was moved away stays in Audiobookshelf, flagged
    missing, until an admin removes items with issues. Bookend leaves it out."""
    abs_server.library.items[ARMADA]["isMissing"] = True
    r = root.get(f"/api/libraries/{AUDIO}/items").json()
    assert r["total"] == 1 and [i["id"] for i in r["items"]] == [PHM]
    sent = abs_server.library.params[f"/api/libraries/{AUDIO}/items"]
    assert sent.get("filter") is None  # the list itself, not the count of missing ones
    r = root.get(f"/api/libraries/{AUDIO}/items", params={"show": "not-started"}).json()
    assert r["total"] == 0 and r["items"] == []
    found = root.get(f"/api/libraries/{AUDIO}/search", params={"q": "Armada"}).json()
    assert ARMADA not in [b["id"] for b in found["books"]]
    shelves = root.get(f"/api/libraries/{AUDIO}/shelves").json()
    assert ARMADA not in [i["id"] for s in shelves for i in s["items"]]


def test_items_refuse_odd_input(root):
    assert root.get(f"/api/libraries/{AUDIO}/items", params={"sort": "evil"}).status_code == 422
    assert root.get(f"/api/libraries/{AUDIO}/items", params={"show": "x"}).status_code == 422
    assert root.get(f"/api/libraries/{AUDIO}/items", params={"limit": 1000}).status_code == 422
    assert root.get("/api/libraries/..%2Fusers/items").status_code in (404, 422)
    assert root.get("/api/libraries/nope/items").status_code == 404


def test_home_shelves(root):
    shelves = root.get(f"/api/libraries/{AUDIO}/shelves").json()
    assert [s["id"] for s in shelves] == [
        "continue-listening",
        "recently-added",
    ]  # empty and series shelves left out
    assert shelves[0]["label"] == "Continue Listening"
    assert shelves[0]["items"][0]["title"] == "Project Hail Mary"
    assert shelves[0]["items"][0]["progress"]["fraction"] == 0.25
    ebooks = root.get(f"/api/libraries/{EBOOKS}/shelves").json()
    assert ebooks[0]["id"] == "continue-reading" and ebooks[0]["items"][0]["id"] == RAMA


def test_search(root):
    r = root.get(f"/api/libraries/{EBOOKS}/search", params={"q": "rama"}).json()
    assert [b["title"] for b in r["books"]] == ["Rendezvous with Rama", "Rama II"]
    assert r["series"] == [{"id": RAMA_SERIES, "name": "Rama"}]
    assert root.get(f"/api/libraries/{EBOOKS}/search", params={"q": "clarke"}).json()["authors"] == [
        {"id": CLARKE, "name": "Arthur C. Clarke"}
    ]
    assert root.get(f"/api/libraries/{EBOOKS}/search").status_code == 422


def test_book_page(root):
    b = root.get(f"/api/items/{PHM}").json()
    assert b["title"] == "Project Hail Mary" and b["author"] == "Andy Weir"
    assert b["authors"] == [{"id": "author-weir", "name": "Andy Weir"}]
    assert b["narrators"] == ["Ray Porter"]
    assert b["description"] == "About Project Hail Mary."
    assert b["chapters"][1] == {"title": "Chapter 2", "start": 600.5, "end": 58000.0}
    assert b["has_audio"] is True and b["ebook"] is None
    rama = root.get(f"/api/items/{RAMA}").json()
    assert rama["has_audio"] is False and rama["ebook"] == {
        "format": "epub",
        "size": 512000,
        "readable": True,
    }
    assert rama["series"] == "Rama #1"
    assert rama["series_list"] == [{"id": RAMA_SERIES, "name": "Rama", "sequence": "1"}]
    assert rama["progress"]["ebook_fraction"] == 0.4
    assert root.get("/api/items/missing-item").status_code == 404


def test_book_page_details(root, abs_server):
    b = root.get(f"/api/items/{RAMA}").json()
    assert b["published_date"] is None and b["tags"] == [] and b["size"] is None
    item = abs_server.library.items[RAMA]
    item["media"]["metadata"].update(publishedDate="1973-06-01", isbn="9780553287899")
    item["media"]["tags"] = ["Classics", 5]
    item["size"] = 3_460_300
    b = root.get(f"/api/items/{RAMA}").json()
    assert (b["published_date"], b["isbn"], b["tags"], b["size"]) == (
        "1973-06-01",
        "9780553287899",
        ["Classics"],
        3_460_300,
    )
    assert (b["publisher"], b["language"], b["genres"], b["added_at"]) == (
        "Ballantine",
        "English",
        ["Science Fiction"],
        1_765_000_000_000,
    )


def test_related_rows_show_the_series_then_the_author(root, abs_server):
    # Rama's page: the rest of the series, and Rama II isn't shown again under the author.
    rows = root.get(f"/api/items/{RAMA}/related").json()
    assert [(r["kind"], r["id"], r["label"]) for r in rows] == [("series", RAMA_SERIES, "More in Rama")]
    assert [b["id"] for b in rows[0]["items"]] == [RAMA2]
    assert rows[0]["items"][0]["title"] == "Rama II" and "progress" in rows[0]["items"][0]
    # Another book by the author, in no series: a second row.
    abs_server.library.items["item-city"] = _book(
        "item-city", EBOOKS, "The City and the Stars", (CLARKE, "Arthur C. Clarke"), tracks=0, ebook="epub"
    )
    rows = root.get(f"/api/items/{RAMA}/related").json()
    assert [(r["kind"], r["label"]) for r in rows] == [
        ("series", "More in Rama"),
        ("author", "More by Arthur C. Clarke"),
    ]
    assert [b["id"] for b in rows[1]["items"]] == ["item-city"]


def test_related_rows_skip_what_cant_be_read(root, kid):
    # Andy Weir isn't known to Audiobookshelf's author lookup here, and the book is in no series.
    assert root.get(f"/api/items/{PHM}/related").json() == []
    assert kid.get(f"/api/items/{RAMA}/related").status_code == 403


def test_author_labels_read_naturally():
    assert (
        library._author_label("Marrs, Jim; Dolan, Richard M.; Zabel, Bryce")
        == "Jim Marrs, Richard M. Dolan and Bryce Zabel"
    )
    assert library._author_label("Arthur C. Clarke") == "Arthur C. Clarke"
    assert library._author_label("Clarke, Arthur C. & Lee, Gentry") == "Arthur C. Clarke and Gentry Lee"


def test_mark_finished_and_back(root, abs_server):
    r = root.post(f"/api/items/{PHM}/finished", json={"finished": True})
    assert r.status_code == 200 and r.json()["progress"]["finished"] is True
    assert abs_server.library.progress["u-root"][PHM]["isFinished"] is True
    r = root.post(f"/api/items/{PHM}/finished", json={"finished": False})
    assert r.json()["progress"]["finished"] is False


def test_covers_come_through_bookend(root, abs_server):
    r = root.get(f"/api/items/{PHM}/cover")
    assert r.status_code == 200 and r.content == b"\x89cover-bytes"
    assert r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "private, max-age=86400"
    r = root.get(f"/api/items/{PHM}/cover", params={"width": 400})
    assert r.headers["content-type"] == "image/webp"
    assert abs_server.library.params[f"/api/items/{PHM}/cover"] == {"width": "400", "format": "webp"}
    assert root.get(f"/api/items/{PHM}/cover", params={"width": 5000}).status_code == 422
    assert root.get(f"/api/items/{RAMA2}/cover").status_code == 404
    assert root.get(f"/api/items/{RAMA2}").json()["cover"] is None


def test_series_page(root, abs_server):
    s = root.get(f"/api/libraries/{EBOOKS}/series/{RAMA_SERIES}").json()
    assert s["name"] == "Rama" and s["description"] == "The Rama books."
    assert [b["title"] for b in s["items"]] == ["Rendezvous with Rama", "Rama II"]
    assert abs_server.library.params[f"/api/libraries/{EBOOKS}/items"]["sort"] == "sequence"


def test_author_page(root):
    a = root.get(f"/api/authors/{CLARKE}").json()
    assert a["name"] == "Arthur C. Clarke" and a["image"] == f"/api/authors/{CLARKE}/image?v=5"
    assert {b["id"] for b in a["items"]} == {RAMA, RAMA2}
    assert a["series"] == [{"id": RAMA_SERIES, "name": "Rama"}]
    r = root.get(f"/api/authors/{CLARKE}/image")
    assert r.status_code == 200 and r.content == b"face"
    assert root.get("/api/authors/nobody").status_code == 404


def test_audiobookshelf_down_is_a_plain_message(root, abs_server):
    abs_server.down = True
    r = root.get("/api/libraries")
    assert r.status_code == 502
    assert r.json()["detail"] == "Can't reach Audiobookshelf."
