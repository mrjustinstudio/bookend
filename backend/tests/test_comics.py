from bookend.db import SessionLocal
from bookend.models import Account
from bookend.services import comics

from .conftest import sign_in
from .fake_kavita import AKIRA, COMICS_LIB, KEY, MANGA_LIB, NOVEL, NOVELS_LIB, SAGA


def connect(root):
    r = root.put("/api/admin/connections/kavita", json={"key": KEY})
    assert r.status_code == 200, r.text
    return r.json()["kavita"]


def let_see_comics(username: str, value: bool | None = True):
    with SessionLocal() as db:
        a = db.query(Account).filter_by(username=username).one()
        a.comics = value
        db.commit()


def test_the_kavita_key_is_checked(root, kavita_server):
    r = root.put("/api/admin/connections/kavita", json={"key": "wrongKey123456"})
    assert r.status_code == 422
    assert r.json()["detail"] == "Kavita turned this key down. Check it was copied whole."
    kavita = connect(root)
    assert kavita["ok"] and kavita["detail"] == "Works. Comics libraries: Comics, Manga."
    # The key travels in a header, not in addresses Kavita might log.
    assert all("apiKey" not in params for _, _, params in kavita_server.calls)


def test_comics_need_the_key(root):
    r = root.get("/api/comics/libraries")
    assert r.status_code == 503
    assert r.json()["detail"] == "Comics need the Kavita key. An admin can add it under Admin, Connections."


def test_who_sees_comics(app, root, kid):
    connect(root)
    assert root.get("/api/auth/status").json()["user"]["sees_comics"] is True  # admins, at first
    assert kid.get("/api/auth/status").json()["user"]["sees_comics"] is False
    r = kid.get("/api/comics/libraries")
    assert r.status_code == 403
    assert r.json()["detail"] == "Comics aren't turned on for you. An admin can turn them on."
    let_see_comics("kid")
    assert kid.get("/api/comics/libraries").status_code == 200
    let_see_comics("Robin", False)
    assert root.get("/api/comics/libraries").status_code == 403


def test_libraries_and_series(root):
    connect(root)
    libs = root.get("/api/comics/libraries").json()
    assert libs == [
        {"id": COMICS_LIB, "name": "Comics", "manga": False, "magazines": False},
        {"id": MANGA_LIB, "name": "Manga", "manga": True, "magazines": False},
    ]
    page = root.get(f"/api/comics/libraries/{MANGA_LIB}/series").json()
    assert page["total"] == 1 and page["pages"] == 1
    assert page["items"] == [
        {
            "id": AKIRA,
            "name": "AKIRA",
            "library_id": MANGA_LIB,
            "pages": 40,
            "cover": f"/api/comics/series/{AKIRA}/cover",
        }
    ]
    # Light novels are text, not comics.
    assert root.get(f"/api/comics/libraries/{NOVELS_LIB}/series").status_code == 404
    assert root.get(f"/api/comics/libraries/{COMICS_LIB}/series?sort=shuffle").status_code == 422
    assert root.get(f"/api/comics/libraries/{COMICS_LIB}/series?size=500").status_code == 422


def test_search_finds_only_comics(root):
    connect(root)
    assert [s["name"] for s in root.get("/api/comics/search?q=a").json()] == ["Saga", "Akira"]
    assert root.get("/api/comics/search?q=novel").json() == []


def test_a_series_lists_its_chapters_in_reading_order(root):
    connect(root)
    s = root.get(f"/api/comics/series/{SAGA}").json()
    assert s["name"] == "Saga" and s["manga"] is False
    assert [(c["title"], c["group"]) for c in s["chapters"]] == [
        ("#1: The Beginning", None),
        ("#2", None),
        ("Saga Annual", "Specials"),
    ]
    assert s["chapters"][0]["place"] is None and s["continue_id"] is None
    akira = root.get(f"/api/comics/series/{AKIRA}").json()
    assert akira["manga"] is True
    assert [(c["title"], c["group"]) for c in akira["chapters"]] == [
        ("Volume 1", "Volume 1"),
        ("Volume 2", "Volume 2"),
    ]
    assert root.get(f"/api/comics/series/{NOVEL}").status_code == 404
    assert root.get("/api/comics/series/999").status_code == 404


def test_pages_and_covers(root, kavita_server):
    connect(root)
    r = root.get("/api/comics/chapters/1001/pages/0")
    assert r.status_code == 200 and r.content == b"page-1001-0"
    assert r.headers["content-type"] == "image/webp"
    assert r.headers["cache-control"] == "private, max-age=86400"
    # Kavita's page address needs the key as well.
    assert kavita_server.calls[-1][2]["apiKey"] == KEY
    assert root.get(f"/api/comics/series/{SAGA}/cover").content == b"cover"
    assert root.get("/api/comics/chapters/1001/cover").headers["content-type"] == "image/png"
    assert root.get("/api/comics/chapters/0/pages/0").status_code == 422
    assert root.get("/api/comics/chapters/1001/pages/-1").status_code == 422


def test_a_chapter_and_its_neighbours(root):
    connect(root)
    ch = root.get("/api/comics/chapters/1002").json()
    assert ch["series_name"] == "Saga" and ch["title"] == "#2" and ch["pages"] == 28
    assert (ch["previous_id"], ch["next_id"]) == (1001, 1003)
    assert ch["place"] is None
    assert root.get("/api/comics/chapters/1001").json()["previous_id"] is None
    assert root.get("/api/comics/chapters/3001").status_code == 404  # a light novel


def test_your_place_is_kept_for_each_person(app, root, kid):
    connect(root)
    let_see_comics("kid")
    r = root.put("/api/comics/chapters/1001/place", json={"page": 5})
    assert r.json()["page"] == 5 and r.json()["finished"] is False
    assert root.get("/api/comics/chapters/1001").json()["place"]["page"] == 5
    assert kid.get("/api/comics/chapters/1001").json()["place"] is None
    phone = sign_in(app, {"username": "Robin", "password": "root password 1"}, ip="192.168.1.60")
    assert phone.get(f"/api/comics/series/{SAGA}").json()["continue_id"] == 1001
    cont = phone.get("/api/comics/continue").json()
    assert cont == [
        {
            "series_id": SAGA,
            "series_name": "Saga",
            "chapter_id": 1001,
            "chapter_title": "#1: The Beginning",
            "page": 5,
            "pages": 28,
            "cover": f"/api/comics/series/{SAGA}/cover",
        }
    ]


def test_the_last_page_finishes_a_chapter(root):
    connect(root)
    r = root.put("/api/comics/chapters/1001/place", json={"page": 99}).json()
    assert r == {"page": 27, "pages": 28, "finished": True, "updated_at": r["updated_at"]}
    s = root.get(f"/api/comics/series/{SAGA}").json()
    assert s["continue_id"] == 1002  # on to the next one
    assert root.get("/api/comics/continue").json() == []
    r = root.put("/api/comics/chapters/1001/place", json={"page": 3, "finished": False}).json()
    assert r["finished"] is False
    r = root.put("/api/comics/chapters/1002/place", json={"page": 0, "finished": True}).json()
    assert r["finished"] is True


def test_kavita_troubles_are_explained(root, kavita_server):
    connect(root)
    kavita_server.down = True
    r = root.get("/api/comics/libraries")
    assert r.status_code == 502
    assert r.json()["detail"] == "Can't reach Kavita."
    assert root.put("/api/comics/chapters/1001/place", json={"page": -1}).status_code == 422


def test_manga_tagged_in_a_comic_library_reads_right_to_left(root, kavita_server):
    connect(root)
    saga = root.get(f"/api/comics/series/{SAGA}").json()
    assert (saga["manga"], saga["manga_from"], saga["direction"]) == (False, None, "auto")
    akira = root.get(f"/api/comics/series/{AKIRA}").json()
    assert (akira["manga"], akira["manga_from"]) == (True, "library")
    # Manga kept in a Comic library: its genres or tags say so.
    comics._tagged_manga.drop()
    kavita_server.metadata[SAGA] = {
        "genres": [{"id": 1, "title": "Action"}],
        "tags": [{"id": 9, "title": " Manga "}],
    }
    saga = root.get(f"/api/comics/series/{SAGA}").json()
    assert (saga["manga"], saga["manga_from"]) == (True, "tags")
    assert root.get("/api/comics/chapters/1001").json()["manga"] is True
    # Chapter names still follow Kavita's library type.
    assert saga["chapters"][0]["title"] == "#1: The Beginning"
    comics._tagged_manga.drop()
    kavita_server.metadata[SAGA] = {"genres": [{"id": 2, "title": "Right to Left"}]}
    assert root.get(f"/api/comics/series/{SAGA}").json()["manga_from"] == "tags"
    # Asked once a while, not on every page.
    asks = [c for c in kavita_server.calls if c[1] == "/api/Series/metadata"]
    root.get(f"/api/comics/series/{SAGA}")
    assert len([c for c in kavita_server.calls if c[1] == "/api/Series/metadata"]) == len(asks)


def test_metadata_trouble_falls_back_to_the_library_type(root, kavita_server, monkeypatch):
    connect(root)
    from bookend.services.kavita import KavitaClient, KavitaError

    def broken(self, series_id):
        raise KavitaError("Kavita answered 500.", 500)

    monkeypatch.setattr(KavitaClient, "series_metadata", broken)
    assert root.get(f"/api/comics/series/{SAGA}").json()["manga"] is False
    assert root.get(f"/api/comics/series/{AKIRA}").json()["manga"] is True


def test_page_order_per_series_for_each_person(app, root, kid):
    connect(root)
    let_see_comics("kid")
    r = root.put(f"/api/comics/series/{SAGA}/direction", json={"direction": "rtl"})
    assert r.status_code == 200 and r.json() == {"series_id": SAGA, "direction": "rtl"}
    assert root.get(f"/api/comics/series/{SAGA}").json()["direction"] == "rtl"
    assert root.get("/api/comics/chapters/1002").json()["direction"] == "rtl"
    # Each person has their own.
    assert kid.get(f"/api/comics/series/{SAGA}").json()["direction"] == "auto"
    assert (
        root.put(f"/api/comics/series/{SAGA}/direction", json={"direction": "ltr"}).json()["direction"]
        == "ltr"
    )
    assert root.get(f"/api/comics/series/{SAGA}").json()["direction"] == "ltr"
    # Auto goes back to the reader setting.
    assert (
        root.put(f"/api/comics/series/{SAGA}/direction", json={"direction": "auto"}).json()["direction"]
        == "auto"
    )
    assert root.get(f"/api/comics/series/{SAGA}").json()["direction"] == "auto"
    with SessionLocal() as db:
        from bookend.models import ComicSeriesDirection

        assert db.query(ComicSeriesDirection).count() == 0
    assert root.put(f"/api/comics/series/{SAGA}/direction", json={"direction": "up"}).status_code == 422
    assert root.put(f"/api/comics/series/{NOVEL}/direction", json={"direction": "rtl"}).status_code == 404
    assert root.put("/api/comics/series/999/direction", json={"direction": "rtl"}).status_code == 404


MAGS_LIB, WIRED, ANNUAL = 4, 40, 41


def add_magazines(kavita_server):
    """A Magazines library with one magazine: four issues, three with dates."""
    from .fake_kavita import _chapter

    kavita_server.libraries.append({"id": MAGS_LIB, "name": "Magazines", "type": 1})
    kavita_server.series[WIRED] = {
        "id": WIRED,
        "name": "Wired",
        "libraryId": MAGS_LIB,
        "pages": 400,
        "created": "2024-01-01T00:00:00",
        "lastChapterAddedUtc": "2024-06-02T10:00:00Z",
    }
    kavita_server.series[ANNUAL] = {
        "id": ANNUAL,
        "name": "Annual Digest",
        "libraryId": MAGS_LIB,
        "pages": 90,
        "created": "2024-02-01T00:00:00",
        "lastChapterAddedUtc": "2024-03-01T10:00:00Z",
    }
    issues = [
        {**_chapter(4001, 1, 100, 1), "releaseDate": "2024-05-01T00:00:00"},
        {**_chapter(4002, 2, 100, 2), "releaseDate": "2024-03-01T00:00:00"},
        {**_chapter(4003, 3, 100, 3), "releaseDate": "0001-01-01T00:00:00"},
        {**_chapter(4004, 4, 100, 4), "releaseDate": "2024-06-01T00:00:00", "titleName": "The AI issue"},
    ]
    kavita_server.volumes[WIRED] = [{"id": 400, "minNumber": -100000, "name": "-100000", "chapters": issues}]
    kavita_server.volumes[ANNUAL] = [
        {"id": 410, "minNumber": -100000, "name": "-100000", "chapters": [_chapter(4101, 1, 90, 1)]}
    ]
    for c in issues:
        kavita_server.chapter_series[c["id"]] = WIRED
    kavita_server.chapter_series[4101] = ANNUAL


def test_magazine_issues_go_by_date_newest_first(root, kavita_server):
    add_magazines(kavita_server)
    connect(root)
    libs = root.get("/api/comics/libraries").json()
    assert [(lib["name"], lib["magazines"]) for lib in libs][-1] == ("Magazines", True)
    assert not any(lib["magazines"] for lib in libs[:-1])
    s = root.get(f"/api/comics/series/{WIRED}").json()
    assert s["magazine"] is True
    assert [(c["title"], c["date"], c["group"]) for c in s["chapters"]] == [
        ("Issue 4: The AI issue", "2024-06-01", None),
        ("Issue 1", "2024-05-01", None),
        ("Issue 2", "2024-03-01", None),
        ("Issue 3", None, None),  # no date: after the dated ones
    ]
    # Next means the newer issue.
    ch = root.get("/api/comics/chapters/4001").json()
    assert (ch["magazine"], ch["date"], ch["previous_id"], ch["next_id"]) == (True, "2024-05-01", 4002, 4004)
    # Finishing an issue: Continue offers the newer one.
    root.put("/api/comics/chapters/4002/place", json={"page": 99, "finished": True})
    assert root.get(f"/api/comics/series/{WIRED}").json()["continue_id"] == 4001
    # Comics keep their own order and names.
    saga = root.get(f"/api/comics/series/{SAGA}").json()
    assert saga["magazine"] is False and saga["chapters"][0]["title"] == "#1: The Beginning"


def test_the_magazines_shelf_and_newest_issue_sort(root, kavita_server):
    add_magazines(kavita_server)
    connect(root)
    r = root.get("/api/comics/magazines").json()
    assert [lib["name"] for lib in r["libraries"]] == ["Magazines"]
    assert [m["name"] for m in r["latest"]] == ["Wired", "Annual Digest"]
    assert r["latest"][0]["issue_at"] > r["latest"][1]["issue_at"]
    page = root.get(f"/api/comics/libraries/{MAGS_LIB}/series?sort=issue").json()
    assert [m["name"] for m in page["items"]] == ["Wired", "Annual Digest"]
    assert (
        root.get(f"/api/comics/libraries/{MAGS_LIB}/series?sort=name").json()["items"][0]["name"]
        == "Annual Digest"
    )
    assert root.get("/api/comics/magazines?size=1").json()["latest"][0]["name"] == "Wired"


def test_no_magazines_library_no_shelf(root):
    connect(root)
    assert root.get("/api/comics/magazines").json() == {"libraries": [], "latest": []}
