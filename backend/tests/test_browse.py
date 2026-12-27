"""A book page's details open a list of every book that shares them."""

from .fake_library import ARMADA, PHM, RAMA, RAMA2
from .test_collections import phm_ebook


def titles(r):
    assert r.status_code == 200, r.text
    return [c["title"] for c in r.json()["items"]]


def test_browse_by_each_detail(root, abs_server):
    abs_server.library.items[ARMADA]["media"]["metadata"]["publisher"] = "Crown"
    abs_server.library.items[RAMA]["media"]["metadata"]["genres"] = ["Science Fiction", "Classics"]
    abs_server.library.items[RAMA2]["media"]["metadata"]["publishedYear"] = "1989"
    abs_server.library.items[PHM]["media"]["tags"] = ["Favourites"]
    phm_ebook(abs_server)

    r = root.get("/api/browse?field=publisher&value=crown")
    assert titles(r) == ["Armada"]
    assert r.json()["label"] == "Publisher" and r.json()["total"] == 1

    # One card per book: Project Hail Mary's two copies are one card.
    everyone = titles(root.get("/api/browse?field=publisher&value=Ballantine"))
    assert everyone.count("Project Hail Mary") == 1 and "Armada" not in everyone
    assert titles(root.get("/api/browse?field=genre&value=classics")) == ["Rendezvous with Rama"]
    assert titles(root.get("/api/browse?field=tag&value=Favourites")) == ["Project Hail Mary"]
    assert titles(root.get("/api/browse?field=year&value=1989")) == ["Rama II"]
    assert titles(root.get("/api/browse?field=narrator&value=Ray%20Porter")) == [
        "Armada",
        "Project Hail Mary",
    ]
    assert "Rama II" in titles(root.get("/api/browse?field=language&value=English"))
    # A series in series order, an author's books by year (oldest first).
    assert titles(root.get("/api/browse?field=series&value=Rama")) == ["Rendezvous with Rama", "Rama II"]
    assert titles(root.get("/api/browse?field=author&value=Arthur%20C.%20Clarke")) == [
        "Rama II",
        "Rendezvous with Rama",
    ]
    # Paging and sorting.
    r = root.get("/api/browse?field=language&value=English&sort=title&desc=true&limit=2&page=1")
    assert r.json()["page"] == 1 and len(r.json()["items"]) == 2


def test_browse_checks_what_it_is_asked(root, kid):
    assert root.get("/api/browse?field=password&value=x").status_code == 422
    assert root.get("/api/browse?field=genre&value=").status_code == 422
    # Only books the person may see.
    assert "Rama II" not in titles(kid.get("/api/browse?field=language&value=English"))
