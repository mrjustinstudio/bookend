"""What each person sees: audiobooks, ebooks, comics and music, turned on and
off for them on the Users page (services/limits.py)."""

from __future__ import annotations

import pytest

from bookend.db import SessionLocal
from bookend.models import Account, Connection
from bookend.services import everything, limits

from .conftest import KID, sign_in
from .fake_kavita import KEY as KAVITA_KEY
from .fake_library import ARMADA, AUDIO, EBOOKS, PHM, RAMA, RAMA2


@pytest.fixture(autouse=True)
def _fresh():
    limits.forget()
    everything.forget()
    yield
    limits.forget()


def choose(username: str, **kinds):
    """Set kinds straight in Bookend's database, as the Users page would."""
    with SessionLocal() as db:
        a = db.query(Account).filter_by(username=username).one()
        for k, v in kinds.items():
            setattr(a, k, v)
        db.commit()
    everything.forget()


def connect_music():
    with SessionLocal() as db:
        db.merge(Connection(kind="navidrome", key="x", ok=True))
        db.commit()


def me(c) -> dict:
    return c.get("/api/auth/status").json()["user"]


def titles(cards) -> set[str]:
    return {c["title"] for c in cards}


def test_kinds_follow_the_connections(root, kid):
    assert me(root)["kinds"] == ["audiobooks", "ebooks", "podcasts"]  # no Kavita, no Navidrome yet
    # What the server has, so the apps can say "not set up" rather than "not for you".
    assert me(kid)["server_kinds"] == ["audiobooks", "ebooks", "podcasts"]
    assert root.put("/api/admin/connections/kavita", json={"key": KAVITA_KEY}).status_code == 200
    assert me(root)["kinds"] == ["audiobooks", "ebooks", "podcasts", "comics"]
    connect_music()
    assert me(root)["kinds"] == ["audiobooks", "ebooks", "podcasts", "comics", "music"]
    # Everyone else sees audiobooks, ebooks and podcasts until an admin chooses more.
    assert me(kid)["kinds"] == ["audiobooks", "ebooks", "podcasts"]
    assert me(kid)["server_kinds"] == ["audiobooks", "ebooks", "podcasts", "comics", "music"]
    choose("kid", music=True, comics=True)
    assert me(kid)["kinds"] == ["audiobooks", "ebooks", "podcasts", "comics", "music"]
    assert me(kid)["sees_comics"] is True


def test_no_ebooks(root):
    choose("Robin", ebooks=False)
    assert {lib["name"] for lib in root.get("/api/libraries").json()} == {"Audiobooks"}
    assert root.get(f"/api/libraries/{EBOOKS}/items").json()["items"] == []
    assert titles(root.get(f"/api/libraries/{AUDIO}/items").json()["items"]) == {
        "Project Hail Mary",
        "Armada",
    }
    all_tab = root.get("/api/all").json()
    assert all_tab["total"] == 2 and titles(all_tab["items"]) == {"Project Hail Mary", "Armada"}
    assert root.get(f"/api/items/{RAMA}").status_code == 404
    r = root.get(f"/api/items/{RAMA}/ebook")
    assert (
        r.status_code == 403
        and r.json()["detail"] == "Ebooks aren't turned on for you. An admin can turn them on."
    )
    found = root.get(f"/api/libraries/{EBOOKS}/search", params={"q": "rama"}).json()
    assert found["books"] == [] and found["series"] == [] and found["authors"] == []
    # Audiobooks still play.
    assert root.get(f"/api/items/{PHM}").status_code == 200


def test_no_audiobooks(root):
    choose("Robin", audiobooks=False)
    assert {lib["name"] for lib in root.get("/api/libraries").json()} == {"eBooks"}
    assert root.get(f"/api/items/{PHM}").status_code == 404
    r = root.post(f"/api/items/{PHM}/play", json={"mime_types": ["audio/mpeg"], "can_play_hls": False})
    assert r.status_code == 403 and r.json()["detail"].startswith("Audiobooks aren't turned on for you.")
    assert root.get(f"/api/items/{PHM}/audio/100").status_code == 403
    shelves = root.get(f"/api/libraries/{AUDIO}/shelves").json()
    assert all(not c["has_audio"] for s in shelves for c in s["items"])
    assert titles(root.get("/api/all").json()["items"]) == {"Rendezvous with Rama", "Rama II"}
    assert root.get(f"/api/items/{RAMA2}").status_code == 200


def test_a_book_with_both_shows_as_what_they_see(root, abs_server):
    phm = abs_server.library.items[PHM]
    phm["media"]["ebookFile"] = {"ino": "9", "ebookFormat": "epub", "metadata": {"size": 1}}
    choose("Robin", audiobooks=False)
    book = root.get(f"/api/items/{PHM}").json()
    assert book["has_audio"] is False and book["duration"] == 0 and book["ebook_format"] == "epub"
    assert book["chapters"] == [] and book["narrator"] is None
    # The ebook file comes through; the audio doesn't.
    assert root.get(f"/api/items/{PHM}/ebook").status_code == 200
    assert root.get(f"/api/items/{PHM}/audio/100").status_code == 403
    page = root.get(f"/api/libraries/{AUDIO}/items").json()
    assert titles(page["items"]) == {"Project Hail Mary"} and page["total"] == 1
    choose("Robin", audiobooks=True, ebooks=False)
    book = root.get(f"/api/items/{PHM}").json()
    assert book["has_audio"] is True and book["ebook_format"] is None and book["ebook"] is None


def test_the_users_page_sets_kinds(root, app, abs_server):
    r = root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")})
    assert r.status_code == 200
    kid = sign_in(app, KID)
    listed = root.get("/api/admin/users").json()
    assert listed["connected"] == ["audiobooks", "ebooks", "podcasts"]
    people = {p["username"]: p for p in listed["users"]}
    assert people["kid"]["kinds"] == ["audiobooks", "ebooks", "podcasts"] and people["Robin"]["kinds"] == [
        "audiobooks",
        "ebooks",
        "podcasts",
        "comics",
        "music",
    ]
    r = root.patch("/api/admin/users/u-kid", json={"kinds": ["ebooks", "music"]})
    assert r.status_code == 200 and r.json()["kinds"] == ["ebooks", "music"] and r.json()["comics"] is False
    assert me(kid)["kinds"] == ["ebooks"]  # music needs Navidrome connected
    connect_music()
    assert me(kid)["kinds"] == ["ebooks", "music"]
    assert kid.get(f"/api/items/{ARMADA}").status_code == 404  # an audiobook
    # The old comics switch still works on its own.
    r = root.patch("/api/admin/users/u-kid", json={"comics": True})
    assert r.json()["kinds"] == ["ebooks", "comics", "music"]
    assert root.patch("/api/admin/users/u-kid", json={"kinds": ["videos"]}).status_code == 422
    r = root.post(
        "/api/admin/users",
        json={"username": "nana", "password": "nana password 1", "kinds": ["audiobooks"]},
    )
    assert r.status_code == 200 and r.json()["kinds"] == ["audiobooks"]


def test_admins_and_people_with_everything_are_not_slowed(root, abs_server):
    """Nobody with every book kind pays for the checks: no extra reads."""
    before = len(abs_server.calls) if hasattr(abs_server, "calls") else None
    assert root.get(f"/api/items/{PHM}/audio/100").status_code == 200
    if before is not None:
        assert not any(path == f"/api/items/{PHM}" for _, path, *_ in abs_server.calls[before:])
