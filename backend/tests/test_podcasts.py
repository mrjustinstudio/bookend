"""Podcasts: Audiobookshelf's podcast libraries, the Podcasts kind, new
episodes, playing episodes with the place kept per episode, marking played,
saving to a phone, and age ratings (services/podcasts.py)."""

from __future__ import annotations

import pytest

from bookend.db import SessionLocal
from bookend.models import Account, PlaySession
from bookend.services import everything, limits, podcasts

from .conftest import KID, sign_in
from .fake_library import AUDIO, PHM, PODCASTS
from .fake_podcasts import LATE, SCIENCE

PLAY = {"mime_types": ["audio/mpeg"], "can_play_hls": False}


@pytest.fixture(autouse=True)
def _fresh():
    limits.forget()
    everything.forget()
    podcasts.forget()
    yield
    limits.forget()
    podcasts.forget()


def choose(username: str, **values):
    with SessionLocal() as db:
        a = db.query(Account).filter_by(username=username).one()
        for k, v in values.items():
            setattr(a, k, v)
        db.commit()
    podcasts.forget()


def lets_kid_see_podcasts(abs_server):
    abs_server.library.access["u-kid"] = [AUDIO, PODCASTS]


def test_podcasts_page_lists_shows_latest_and_new(root):
    assert "podcasts" in root.get("/api/auth/status").json()["user"]["kinds"]
    r = root.get("/api/podcasts")
    assert r.status_code == 200, r.text
    page = r.json()
    assert page["libraries"] == [{"id": PODCASTS, "name": "Podcasts"}]
    assert root.get("/api/podcasts/libraries").json() == page["libraries"]
    shows = {s["title"]: s for s in page["shows"]}
    assert list(shows) == ["Late Night Talk", "Science Hour"]
    assert shows["Science Hour"]["episodes"] == 2
    assert shows["Science Hour"]["new"] == 1  # Comets came out 3 days ago; Stars 60
    assert shows["Late Night Talk"]["new"] == 1
    assert shows["Late Night Talk"]["explicit"] is True
    assert shows["Science Hour"]["cover"].startswith(f"/api/items/{SCIENCE}/cover")
    assert [e["title"] for e in page["latest"]] == ["Opening night", "Comets", "Stars"]
    assert [e["new"] for e in page["latest"]] == [True, True, False]
    assert page["latest"][1]["summary"] == "All about Comets.\nSecond & last part."
    assert page["continue"] == []
    # Feeds' private addresses never leave Bookend.
    assert "secret" not in r.text and "feeds.example" not in r.text


def test_show_page_has_every_episode_newest_first(root):
    show = root.get(f"/api/podcasts/shows/{SCIENCE}").json()
    assert show["title"] == "Science Hour" and show["author"] == "Sam Lee"
    assert show["description"] == "The Science Hour show."
    assert [e["title"] for e in show["episode_list"]] == ["Comets", "Stars"]
    assert show["new"] == 1
    oldest = root.get(f"/api/podcasts/shows/{SCIENCE}", params={"sort": "oldest"}).json()
    assert [e["title"] for e in oldest["episode_list"]] == ["Stars", "Comets"]
    one = root.get(f"/api/podcasts/shows/{SCIENCE}/episodes/ep-s2").json()
    assert one["description"] == "All about Comets.\nSecond & last part."
    assert one["duration"] == 1200.0
    assert root.get(f"/api/podcasts/shows/{SCIENCE}/episodes/nope").status_code == 404
    # A podcast isn't a book, and a book isn't a podcast.
    assert root.get(f"/api/items/{SCIENCE}").status_code == 404
    assert root.get(f"/api/podcasts/shows/{PHM}").status_code == 404


def test_an_episode_plays_and_keeps_its_place(root, abs_server):
    r = root.post(f"/api/podcasts/shows/{SCIENCE}/episodes/ep-s2/play", json=PLAY)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["podcast"] is True and s["episode_id"] == "ep-s2"
    assert s["item_id"] == SCIENCE and s["title"] == "Comets" and s["author"] == "Sam Lee"
    assert s["show"] == "Science Hour"
    assert s["tracks"][0]["url"] == f"/api/podcasts/shows/{SCIENCE}/audio/502"
    assert s["chapters"] == [{"start": 0.0, "end": 1200.0, "title": "Comets"}]
    assert isinstance(s["speed"], float)
    audio = root.get(s["tracks"][0]["url"], headers={"Range": "bytes=0-9"})
    assert audio.status_code == 206 and len(audio.content) == 10

    assert root.post(
        f"/api/play/{s['session_id']}/save", json={"current_time": 300, "time_listened": 10, "duration": 1200}
    ).json() == {"open": True}
    p = abs_server.library.progress["u-root"][f"{SCIENCE}/ep-s2"]
    assert p["currentTime"] == 300 and p["episodeId"] == "ep-s2"
    page = root.get("/api/podcasts").json()
    assert [e["title"] for e in page["continue"]] == ["Comets"]
    assert page["continue"][0]["progress"]["current_time"] == 300
    science = next(x for x in page["shows"] if x["id"] == SCIENCE)
    assert science["new"] == 0  # started, so no longer new

    # Audiobookshelf restarted: the place goes straight to the episode.
    abs_server.library.sessions.clear()
    r = root.post(
        f"/api/play/{s['session_id']}/save", json={"current_time": 400, "time_listened": 5, "duration": 1200}
    )
    assert r.json() == {"open": False}
    assert abs_server.library.progress["u-root"][f"{SCIENCE}/ep-s2"]["currentTime"] == 400
    assert f"{SCIENCE}" not in abs_server.library.progress["u-root"]  # never saved as a book


def test_the_session_remembers_its_episode(root):
    s = root.post(f"/api/podcasts/shows/{LATE}/episodes/ep-l1/play", json=PLAY).json()
    with SessionLocal() as db:
        ps = db.get(PlaySession, s["session_id"])
        assert (ps.item_id, ps.episode_id) == (LATE, "ep-l1")
    place = root.get(f"/api/play/{s['session_id']}/place").json()
    assert place["moved"] is False
    assert root.post(
        f"/api/play/{s['session_id']}/close", json={"current_time": 60, "time_listened": 60, "duration": 3600}
    ).json() == {"closed": True}


def test_mark_played_one_or_many(root, abs_server):
    r = root.post(
        f"/api/podcasts/shows/{SCIENCE}/finished", json={"episode_ids": ["ep-s2"], "finished": True}
    )
    assert r.json() == {"changed": 1}
    assert abs_server.library.progress["u-root"][f"{SCIENCE}/ep-s2"]["isFinished"] is True
    page = root.get("/api/podcasts").json()
    assert "Comets" not in [e["title"] for e in page["latest"]]  # finished ones leave the newest list
    r = root.post(
        f"/api/podcasts/shows/{SCIENCE}/finished",
        json={"episode_ids": ["ep-s1", "ep-s2", "nope"], "finished": False},
    )
    assert r.json() == {"changed": 2}
    assert abs_server.library.podcasts.batch_calls[-1] == [
        {"libraryItemId": SCIENCE, "episodeId": "ep-s1", "isFinished": False},
        {"libraryItemId": SCIENCE, "episodeId": "ep-s2", "isFinished": False},
    ]
    assert abs_server.library.progress["u-root"][f"{SCIENCE}/ep-s2"]["isFinished"] is False
    # An Audiobookshelf without the batch route gets one call each.
    abs_server.library.podcasts.has_batch = False
    r = root.post(
        f"/api/podcasts/shows/{SCIENCE}/finished", json={"episode_ids": ["ep-s1", "ep-s2"], "finished": True}
    )
    assert r.json() == {"changed": 2}
    assert all(
        abs_server.library.progress["u-root"][f"{SCIENCE}/{e}"]["isFinished"] for e in ("ep-s1", "ep-s2")
    )
    bad = root.post(
        f"/api/podcasts/shows/{SCIENCE}/finished", json={"episode_ids": ["nope"], "finished": True}
    )
    assert bad.status_code == 404


def test_saving_an_episode_to_a_phone(root, kid, abs_server):
    files = root.get(f"/api/podcasts/shows/{SCIENCE}/episodes/ep-s1/saving").json()
    assert files["podcast"] is True and files["episode_id"] == "ep-s1" and files["show"] == "Science Hour"
    assert files["size"] == 1024 and files["duration"] == 1800.0
    assert files["tracks"][0]["url"] == f"/api/podcasts/shows/{SCIENCE}/audio/501"
    r = root.post(
        f"/api/podcasts/shows/{SCIENCE}/episodes/ep-s1/place",
        json={"current_time": 90, "duration": 1800, "listened_at": 1},
    )
    assert r.json() == {"saved": True, "progress": None}
    assert abs_server.library.progress["u-root"][f"{SCIENCE}/ep-s1"]["currentTime"] == 90
    # Only for people who may save to their phone.
    lets_kid_see_podcasts(abs_server)
    assert kid.get(f"/api/podcasts/shows/{SCIENCE}/episodes/ep-s1/saving").status_code == 403


def test_podcasts_follow_the_kind_and_libraries(app, abs_server):
    kid = sign_in(app, KID)
    assert "podcasts" in kid.get("/api/auth/status").json()["user"]["kinds"]
    # Audiobookshelf doesn't let the kid see the podcast library yet.
    assert kid.get("/api/podcasts").json() == {"libraries": [], "continue": [], "latest": [], "shows": []}
    assert kid.get(f"/api/podcasts/shows/{SCIENCE}").status_code == 403
    lets_kid_see_podcasts(abs_server)
    assert len(kid.get("/api/podcasts").json()["shows"]) == 2
    # An admin turns podcasts off for them.
    choose("kid", podcasts=False)
    assert "podcasts" not in kid.get("/api/auth/status").json()["user"]["kinds"]
    for path in (
        "/api/podcasts",
        f"/api/podcasts/shows/{SCIENCE}",
        f"/api/podcasts/shows/{SCIENCE}/audio/501",
    ):
        r = kid.get(path)
        assert r.status_code == 403 and "Podcasts aren't turned on" in r.json()["detail"], path
    # Nor can a book route hand them a podcast's audio.
    assert kid.get(f"/api/items/{SCIENCE}/audio/501").status_code == 404
    assert kid.post(f"/api/podcasts/shows/{SCIENCE}/episodes/ep-s1/play", json=PLAY).status_code == 403


def test_age_ratings_hide_explicit_podcasts(app, abs_server):
    lets_kid_see_podcasts(abs_server)
    kid = sign_in(app, KID)
    choose("kid", max_rating="teen")
    page = kid.get("/api/podcasts").json()
    # Late Night Talk's feed says explicit (Adult); Science Hour's genres say Kids.
    assert [s["title"] for s in page["shows"]] == ["Science Hour"]
    assert [e["show"] for e in page["latest"]] == ["Science Hour", "Science Hour"]
    assert kid.get(f"/api/podcasts/shows/{LATE}").status_code == 403
    assert kid.get(f"/api/podcasts/shows/{LATE}/audio/601").status_code == 403
    assert kid.post(f"/api/podcasts/shows/{LATE}/episodes/ep-l1/play", json=PLAY).status_code == 403
    ok = kid.post(f"/api/podcasts/shows/{SCIENCE}/episodes/ep-s1/play", json=PLAY)
    assert ok.status_code == 200, ok.text
    assert kid.get(ok.json()["tracks"][0]["url"]).status_code == 200


def test_users_and_ratings_pages_know_podcasts(root, app, abs_server):
    assert (
        root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")}).status_code
        == 200
    )
    sign_in(app, KID)
    users = root.get("/api/admin/users").json()
    assert users["connected"] == ["audiobooks", "ebooks", "podcasts"]
    kid = next(u for u in users["users"] if u["username"] == "kid")
    assert kid["kinds"] == ["audiobooks", "ebooks", "podcasts"]
    r = root.patch("/api/admin/users/u-kid", json={"kinds": ["audiobooks", "podcasts"]})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        a = db.query(Account).filter_by(username="kid").one()
        assert (a.podcasts, a.ebooks) == (True, False)
    rated = root.get("/api/admin/ratings", params={"kind": "podcast"}).json()
    rows = {t["title"]: t for t in rated["items"]}
    assert rows["Late Night Talk"]["rating"] == "adult"
    assert rows["Science Hour"]["rating"] == "kids"
    assert "podcast" in root.get("/api/admin/ratings/standards").json()["ready"]
    assert root.get("/api/admin/ratings/standards").json()["unrated"]["podcasts"] is False
