"""Music from Navidrome (services/navidrome.py, services/music.py,
api/music.py), against a stand-in Subsonic server."""

from __future__ import annotations

import pytest

from bookend.db import SessionLocal
from bookend.models import Account
from bookend.services import everything, limits, music

from .fake_navidrome import BOATS, LOUD, NIGHT, OWLS, PASSWORD, SONG_BYTES, URL, USER, VALE


@pytest.fixture(autouse=True)
def _fresh():
    limits.forget()
    music.forget()
    yield
    limits.forget()
    music.forget()


def connect(root, password=PASSWORD, url=URL, username=USER):
    return root.put(
        "/api/admin/connections/navidrome", json={"url": url, "username": username, "password": password}
    )


def choose(username: str, **fields):
    with SessionLocal() as db:
        a = db.query(Account).filter_by(username=username).one()
        for k, v in fields.items():
            setattr(a, k, v)
        db.commit()
    everything.forget()
    music.forget()


def names(items, key="name") -> list[str]:
    return [i[key] for i in items]


# --- connecting -------------------------------------------------------------------


def test_an_admin_connects_navidrome(root, navidrome_server):
    assert root.get("/api/music/artists").status_code == 503  # not connected yet
    r = connect(root, password="wrong password")
    assert r.status_code == 422 and r.json()["detail"] == "Navidrome turned down the user name or password."
    r = connect(root, url="navidrome.test")
    assert r.status_code == 422 and "http://" in r.json()["detail"]
    r = connect(root)
    assert r.status_code == 200, r.text
    nd = r.json()["navidrome"]
    assert nd["ok"] is True and nd["url"] == URL and nd["username"] == USER
    assert nd["detail"] == "Works. Navidrome 0.66.0, signed in as bookend; 2 artists."
    # The password never comes back, and is never sent to Navidrome as itself.
    assert PASSWORD not in root.get("/api/admin/connections").text
    assert all("p" not in params for _, params in navidrome_server.calls)
    assert "music" in root.get("/api/auth/status").json()["user"]["kinds"]
    # Changing the address or user keeps the password when it's left blank.
    assert connect(root, password="").status_code == 200
    assert root.post("/api/admin/connections/navidrome/check").json()["navidrome"]["ok"] is True
    assert (
        root.put(
            "/api/admin/connections/navidrome", json={"url": URL, "username": "x", "password": ""}
        ).status_code
        == 422
    )
    assert root.delete("/api/admin/connections/navidrome").status_code == 200
    assert root.get("/api/music/artists").status_code == 503


def test_music_is_for_people_who_see_it(root, kid):
    connect(root)
    r = kid.get("/api/music/albums")
    assert (
        r.status_code == 403
        and r.json()["detail"] == "Music isn't turned on for you. An admin can turn it on."
    )
    choose("kid", music=True)
    assert kid.get("/api/music/albums").status_code == 200


# --- browsing ---------------------------------------------------------------------


def test_artists_albums_and_songs(root):
    connect(root)
    assert names(root.get("/api/music/artists").json()) == ["Mira Vale", "The Quiet Owls"]
    newest = root.get("/api/music/albums").json()
    assert names(newest["items"]) == ["Loud Hours", "Paper Boats", "Night Garden"] and newest["more"] is False
    by_name = root.get("/api/music/albums", params={"sort": "name", "size": 2}).json()
    assert names(by_name["items"]) == ["Loud Hours", "Night Garden"] and by_name["more"] is True
    album = root.get(f"/api/music/albums/{NIGHT}").json()
    assert album["artist"] == "The Quiet Owls" and album["explicit"] == "clean" and album["songs"] == 2
    assert names(album["song_list"], "title") == ["Moth Lanterns", "Fern Hour"]
    song = album["song_list"][0]
    assert song["url"] == "/api/music/stream/s-1" and song["cover"] == f"/api/music/cover/{NIGHT}"
    owls = root.get(f"/api/music/artists/{OWLS}").json()
    assert sorted(names(owls["album_list"])) == ["Loud Hours", "Night Garden"]
    assert root.get("/api/music/albums/al-404").status_code == 404
    assert names(root.get("/api/music/playlists").json()) == ["Road trip"]
    trip = root.get("/api/music/playlists/pl-1").json()
    assert names(trip["song_list"], "title") == ["Moth Lanterns", "Static Bloom", "Folded Sails"]
    found = root.get("/api/music/search", params={"q": "boat"}).json()
    assert names(found["albums"]) == ["Paper Boats"] and found["songs"] == [] and found["artists"] == []


def test_songs_stream_with_seeking_and_covers_come_through(root, navidrome_server):
    connect(root)
    whole = root.get("/api/music/stream/s-1")
    assert whole.status_code == 200 and whole.content == SONG_BYTES
    assert whole.headers["accept-ranges"] == "bytes" and whole.headers["content-type"] == "audio/mpeg"
    part = root.get("/api/music/stream/s-1", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and part.content == SONG_BYTES[100:200]
    assert part.headers["content-range"] == f"bytes 100-199/{len(SONG_BYTES)}"
    assert root.get("/api/music/stream/s-404").status_code == 404
    cover = root.get(f"/api/music/cover/{NIGHT}")
    assert cover.status_code == 200 and cover.headers["content-type"] == "image/png"
    assert cover.content.startswith(b"\x89PNG")
    assert root.get("/api/music/cover/../../etc").status_code == 404


def test_playing_and_heard_go_to_navidrome(root, navidrome_server):
    connect(root)
    assert root.post("/api/music/played/s-2", json={"submission": False}).json() == {"ok": True}
    assert root.post("/api/music/played/s-2", json={"submission": True}).status_code == 200
    assert navidrome_server.scrobbles == [("s-2", "false"), ("s-2", "true")]


def test_navidrome_down_says_so(root, navidrome_server):
    connect(root)
    navidrome_server.down = True
    r = root.get("/api/music/albums")
    assert r.status_code == 502 and r.json()["detail"] == "Bookend couldn't reach Navidrome."


# --- age ratings ------------------------------------------------------------------


def test_music_above_their_highest_rating_is_hidden(root, kid):
    connect(root)
    choose("kid", music=True, max_rating="kids")
    # Clean is Kids; explicit is Teen; Paper Boats has no tag, so it's unrated.
    assert names(kid.get("/api/music/albums").json()["items"]) == ["Night Garden"]
    assert kid.get(f"/api/music/albums/{LOUD}").status_code == 403
    assert kid.get(f"/api/music/albums/{BOATS}").status_code == 403
    assert names(kid.get("/api/music/artists").json()) == ["The Quiet Owls"]
    assert kid.get(f"/api/music/artists/{VALE}").status_code == 403
    assert names(kid.get("/api/music/playlists/pl-1").json()["song_list"], "title") == ["Moth Lanterns"]
    assert kid.get("/api/music/stream/s-3").status_code == 403
    assert kid.get("/api/music/stream/s-1").status_code == 200
    assert [a["name"] for a in kid.get("/api/music/search", params={"q": "a"}).json()["albums"]] == [
        "Night Garden"
    ]
    # Teen hears the explicit album (the standards' default), still not unrated music.
    choose("kid", max_rating="teen")
    assert sorted(names(kid.get("/api/music/albums").json()["items"])) == ["Loud Hours", "Night Garden"]
    # An admin rates Paper Boats by hand, or shows unrated music.
    r = root.put(
        "/api/admin/ratings",
        json={"kind": "music", "items": [{"ref": BOATS, "title": "Paper Boats"}], "rating": "kids"},
    )
    assert r.status_code == 200
    choose("kid", max_rating="kids")
    assert sorted(names(kid.get("/api/music/albums").json()["items"])) == ["Night Garden", "Paper Boats"]
    assert kid.get("/api/music/stream/s-5").status_code == 200


def test_the_ratings_page_lists_albums(root):
    connect(root)
    standards = root.get("/api/admin/ratings/standards").json()
    assert standards["ready"] == ["book", "podcast", "music"]
    page = root.get("/api/admin/ratings", params={"kind": "music"}).json()
    rows = {r["title"]: r for r in page["items"]}
    assert rows["Loud Hours"]["rating"] == "teen" and rows["Loud Hours"]["author"] == "The Quiet Owls"
    assert rows["Loud Hours"]["sources"] == [
        {"source": "navidrome", "name": "Navidrome", "said": "Explicit", "rating": "teen"}
    ]
    assert rows["Night Garden"]["rating"] == "kids"
    assert rows["Paper Boats"]["rating"] is None
    assert page["counts"]["unrated"] == 1
