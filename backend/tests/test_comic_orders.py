"""A folder of numbered comics (a reading order) shows as one series."""

from bookend.services import comic_orders, everything

from .fake_kavita import COMICS_LIB, LOOSE, SAGA, _chapter
from .test_comics import connect

FOLDER = "/comics/Complete, Chronological Hero Crossover"
NAMES = [
    "000- Official Checklist",
    "001- The Night Watch Council",
    "002- Star Squad 536",
    "010- Hero Crossover 01",
]


def add_reading_order(kavita):
    """Four numbered files in one folder, each its own Kavita series, listed
    out of order; plus Saga with a folder of its own."""
    kavita.series[SAGA]["folderPath"] = "/comics/Saga"
    for n, name in reversed(list(enumerate(NAMES))):
        sid, cid = 500 + n, 5000 + n
        kavita.series[sid] = {
            "id": sid,
            "name": name,
            "localizedName": "",
            "libraryId": COMICS_LIB,
            "pages": 20,
            "folderPath": "/comics",
            "lowestFolderPath": FOLDER,
        }
        kavita.volumes[sid] = [
            {
                "id": 900 + n,
                "minNumber": LOOSE,
                "name": "-100000",
                "chapters": [_chapter(cid, LOOSE, 20, 0, title=name)],
            }
        ]
        kavita.chapter_series[cid] = sid
    everything.forget()


def test_numbered_names_and_folders():
    assert comic_orders.numbered("002- Star Squad 536") == (2, "Star Squad 536")
    assert comic_orders.numbered("12 - Mothman") == (12, "Mothman")
    assert comic_orders.numbered("Star Squad 536") is None
    assert comic_orders.numbered("1963") is None
    assert comic_orders.folder_name("D:\\Comics\\Hero Crossover\\") == "Hero Crossover"
    # Two numbered files among many series isn't a reading order.
    cards = [{"id": str(i), "library_id": "1", "folder": "/c/x", "raw_name": f"Series {i}"} for i in range(8)]
    cards += [{"id": "90", "library_id": "1", "folder": "/c/x", "raw_name": "01 - Preview"}]
    assert comic_orders.find(cards) == {}


def test_a_reading_order_is_one_card_in_order(root, kavita_server):
    connect(root)
    add_reading_order(kavita_server)
    everything_ = root.get("/api/all?limit=200").json()["items"]
    orders = [c for c in everything_ if c.get("order")]
    assert len(orders) == 1
    order = orders[0]
    assert order["title"] == "Complete, Chronological Hero Crossover"
    assert order["issues"] == 4 and order["formats"] == ["comic"]
    assert "folder" not in order and "raw_name" not in order
    assert not any(c["title"].startswith("00") for c in everything_)

    # The Comics library lists it once, by name.
    shelf = root.get(f"/api/comics/libraries/{COMICS_LIB}/series?sort=name").json()
    assert [s["name"] for s in shelf["items"]] == ["Complete, Chronological Hero Crossover", "Saga"]
    assert shelf["total"] == 2 and shelf["items"][0]["issues"] == 4

    # Its page: the issues in number order, named without their numbers.
    page = root.get(f"/api/comics/series/{order['id']}").json()
    assert page["order"] is True and page["name"] == "Complete, Chronological Hero Crossover"
    assert [c["title"] for c in page["chapters"]] == [
        "Official Checklist",
        "The Night Watch Council",
        "Star Squad 536",
        "Hero Crossover 01",
    ]
    assert page["continue_id"] is None

    # The reader steps across the order, and "back" goes to the order.
    second = root.get("/api/comics/chapters/5001").json()
    assert (second["previous_id"], second["next_id"]) == (5000, 5002)
    assert second["series_link"] == order["id"]
    assert second["series_name"] == "Complete, Chronological Hero Crossover"
    assert root.put("/api/comics/chapters/5001/place", json={"page": 19}).json()["finished"] is True
    assert root.get(f"/api/comics/series/{order['id']}").json()["continue_id"] == 5002
    reading = root.get("/api/all?show=in-progress").json()["items"]
    assert order["id"] in [c["id"] for c in reading]

    # Searching for one issue finds the order.
    found = root.get("/api/comics/search?q=star%20squad").json()
    assert [f["id"] for f in found] == [order["id"]]


def test_order_ids_are_checked(root, kavita_server):
    connect(root)
    assert root.get("/api/comics/series/order-zzz").status_code == 422
    assert root.get("/api/comics/series/order-0123456789ab").status_code == 404
