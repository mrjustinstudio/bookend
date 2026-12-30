import time

import pytest

from bookend.db import SessionLocal
from bookend.models import PlaySession
from bookend.services import playback
from bookend.services.abs import AbsError

from .fake_library import ARMADA, AUDIO_BYTES, PHM, RAMA, WMA

BROWSER = {"mime_types": ["audio/mpeg", "audio/mp4", "audio/flac"], "can_play_hls": True}


def play(client, item_id=PHM, body=BROWSER):
    r = client.post(f"/api/items/{item_id}/play", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_play_starts_a_session_where_you_stopped(root, abs_server):
    s = play(root)
    assert s == {
        "session_id": "play-1",
        "item_id": PHM,
        "title": "Project Hail Mary",
        "author": "Andy Weir",
        "cover": f"/api/items/{PHM}/cover?v=1765000000111",
        "duration": 58000.0,
        "start_time": 14500.0,  # root's place, saved by any device
        "converted": False,
        "tracks": [
            {
                "index": 1,
                "start_offset": 0.0,
                "duration": 58000.0,
                "mime_type": "audio/mpeg",
                "url": f"/api/items/{PHM}/audio/100",
            }
        ],
        "chapters": [
            {"start": 0.0, "end": 600.5, "title": "Chapter 1"},
            {"start": 600.5, "end": 58000.0, "title": "Chapter 2"},
        ],
        "speed": 1.0,
    }
    sent = abs_server.library.play_bodies[-1]
    assert sent["deviceInfo"]["clientName"] == "Bookend"
    assert sent["deviceInfo"]["deviceId"].startswith("bookend-u-root-")
    assert sent["supportedMimeTypes"] == BROWSER["mime_types"]
    assert sent["forceDirectPlay"] is False and sent["forceTranscode"] is False
    assert sent["user-agent"] == "testclient"  # ABS shows the browser in its stats


def test_same_device_keeps_its_device_id(root, abs_server):
    play(root)
    play(root, ARMADA)
    first, second = abs_server.library.play_bodies
    assert first["deviceInfo"]["deviceId"] == second["deviceInfo"]["deviceId"]


def test_a_book_in_many_files_plays_as_one_timeline(root):
    s = play(root, ARMADA)
    assert [t["url"] for t in s["tracks"]] == [f"/api/items/{ARMADA}/audio/{n}" for n in (100, 101, 102)]
    assert [round(t["start_offset"], 2) for t in s["tracks"]] == [0, 14333.33, 28666.67]
    assert s["start_time"] == 0


def test_book_without_audio_says_so(root):
    r = root.post(f"/api/items/{RAMA}/play", json=BROWSER)
    assert r.status_code == 409
    assert r.json()["detail"] == "This book has no audio to play."


def test_play_needs_sign_in_and_access(client, kid):
    assert client.post(f"/api/items/{PHM}/play", json=BROWSER).status_code == 401
    assert kid.post(f"/api/items/{RAMA}/play", json=BROWSER).status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"mime_types": ["audio/mpeg; codecs=mp3"]},
        {"mime_types": ["<script>"]},
        {"mime_types": ["audio/mpeg"] * 41},
    ],
)
def test_play_checks_what_it_is_sent(root, body):
    assert root.post(f"/api/items/{PHM}/play", json=body).status_code == 422


def test_files_a_browser_cant_play_are_converted(root, kid, abs_server):
    abs_server.library.add_old_recording()
    s = play(root, WMA)
    assert s["converted"] is True
    assert s["tracks"] == [
        {
            "index": 1,
            "start_offset": 0.0,
            "duration": 100.0,
            "mime_type": "application/vnd.apple.mpegurl",
            "url": "/api/play/play-1/stream/output.m3u8",
        }
    ]
    r = root.get(s["tracks"][0]["url"])
    assert r.status_code == 200 and "output-0.ts" in r.text
    assert root.get("/api/play/play-1/stream/output-0.ts").content == b"ts-bytes"
    # Only the person who started it gets the stream.
    assert kid.get("/api/play/play-1/stream/output.m3u8").status_code == 404
    assert root.get("/api/play/play-1/stream/output.exe").status_code == 422


def test_without_hls_the_files_play_as_they_are(root, abs_server):
    abs_server.library.add_old_recording()
    s = play(root, WMA, {"mime_types": ["audio/mpeg"], "can_play_hls": False})
    assert s["converted"] is False
    assert abs_server.library.play_bodies[-1]["forceDirectPlay"] is True
    # A session that isn't converted has no stream.
    assert root.get(f"/api/play/{s['session_id']}/stream/output.m3u8").status_code == 404


def test_audio_comes_through_bookend_with_seeking(root, abs_server):
    r = root.get(f"/api/items/{PHM}/audio/100")
    assert r.status_code == 200
    assert r.content == AUDIO_BYTES
    assert r.headers["content-type"] == "audio/mpeg"
    assert r.headers["accept-ranges"] == "bytes"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"

    r = root.get(f"/api/items/{PHM}/audio/100", headers={"Range": "bytes=10-19"})
    assert r.status_code == 206
    assert r.content == AUDIO_BYTES[10:20]
    assert r.headers["content-range"] == "bytes 10-19/1024"
    assert r.headers["content-length"] == "10"

    r = root.get(f"/api/items/{PHM}/audio/100", headers={"Range": "bytes=5000-"})
    assert r.status_code == 416

    sent = abs_server.calls_to(f"/api/items/{PHM}/file/100")[-1]
    assert sent["authorization"].startswith("Bearer ")
    assert sent["x-forwarded-for"] == "192.168.1.50"


def test_audio_needs_sign_in_and_access(client, root, kid):
    assert client.get(f"/api/items/{PHM}/audio/100").status_code == 401
    assert root.get(f"/api/items/{PHM}/audio/999").status_code == 404
    assert kid.get(f"/api/items/{PHM}/audio/100").status_code == 200
    r = kid.get(f"/api/items/{RAMA}/audio/100")
    assert r.status_code == 403
    assert r.json()["detail"] == "Audiobookshelf doesn't let you see that."


def test_audio_renews_a_forgotten_key(root, abs_server):
    abs_server.access.clear()  # ABS forgot the access key; the refresh key still works
    assert root.get(f"/api/items/{PHM}/audio/100").status_code == 200
    assert len(abs_server.calls_to("/auth/refresh")) == 1


def test_audio_signs_out_when_abs_ends_the_sign_in(kid, abs_server):
    abs_server.revoke_all("u-kid")
    r = kid.get(f"/api/items/{PHM}/audio/100")
    assert r.status_code == 401
    assert kid.get("/api/auth/status").json()["user"] is None


def test_saving_the_place_and_listening_time(root, abs_server):
    sid = play(root)["session_id"]
    r = root.post(
        f"/api/play/{sid}/save", json={"current_time": 15000, "time_listened": 15, "duration": 58000}
    )
    assert r.json() == {"open": True}
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 15000
    assert abs_server.library.listened[sid] == 15

    r = root.post(
        f"/api/play/{sid}/close", json={"current_time": 15030, "time_listened": 30, "duration": 58000}
    )
    assert r.json() == {"closed": True}
    assert sid not in abs_server.library.sessions
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 15030
    # A closed session can't be saved to.
    r = root.post(f"/api/play/{sid}/save", json={"current_time": 1})
    assert r.status_code == 404


def test_saving_after_abs_forgot_the_session(root, abs_server):
    sid = play(root)["session_id"]
    abs_server.library.sessions.clear()  # ABS restarted
    r = root.post(
        f"/api/play/{sid}/save", json={"current_time": 29000, "time_listened": 15, "duration": 58000}
    )
    assert r.json() == {"open": False}
    progress = abs_server.library.progress["u-root"][PHM]
    assert progress["currentTime"] == 29000 and progress["progress"] == 0.5
    # The app starts a new session; the old one is gone.
    assert root.post(f"/api/play/{sid}/save", json={"current_time": 1}).status_code == 404

    sid = play(root)["session_id"]
    abs_server.library.sessions.clear()
    assert root.post(f"/api/play/{sid}/close", json={"current_time": 29500}).json() == {"closed": True}
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 29500


def _ended_meanwhile(monkeypatch, name, answer):
    """Audiobookshelf answers just as another request (the app's own close,
    or a new session clearing old ones) takes the session's row away."""
    real = getattr(playback, name)

    def racing(abs_, session_id, *args, **kwargs):
        result = real(abs_, session_id, *args, **kwargs)
        with SessionLocal() as other:
            other.query(PlaySession).filter(PlaySession.id == session_id).delete()
            other.commit()
        return answer if answer is not None else result

    monkeypatch.setattr(playback, name, racing)


@pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning")
@pytest.mark.parametrize("abs_still_has_it", [True, False])
def test_a_save_while_the_session_ends_is_no_error(root, monkeypatch, abs_still_has_it):
    sid = play(root)["session_id"]
    _ended_meanwhile(monkeypatch, "save", abs_still_has_it)
    r = root.post(f"/api/play/{sid}/save", json={"current_time": 15000, "time_listened": 15})
    # The session is gone either way, so the app starts a new one when it plays on.
    assert r.status_code == 200 and r.json() == {"open": False}
    assert root.post(f"/api/play/{sid}/save", json={"current_time": 1}).status_code == 404


@pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning")
def test_two_closes_at_once_are_no_error(root, monkeypatch, abs_server):
    sid = play(root)["session_id"]
    _ended_meanwhile(monkeypatch, "close", None)
    r = root.post(f"/api/play/{sid}/close", json={"current_time": 15030, "time_listened": 30})
    assert r.status_code == 200 and r.json() == {"closed": True}
    assert abs_server.library.progress["u-root"][PHM]["currentTime"] == 15030


def test_sessions_belong_to_one_person(root, kid):
    sid = play(root)["session_id"]
    assert kid.post(f"/api/play/{sid}/save", json={"current_time": 1}).status_code == 404
    assert kid.post(f"/api/play/{sid}/close", json={"current_time": 1}).status_code == 404
    assert kid.get(f"/api/play/{sid}/place").status_code == 404


@pytest.mark.parametrize(
    "body",
    [{"current_time": -1}, {"current_time": 1, "time_listened": 100_000}, {}, {"current_time": "soon"}],
)
def test_save_checks_what_it_is_sent(root, body):
    sid = play(root)["session_id"]
    assert root.post(f"/api/play/{sid}/save", json=body).status_code == 422


def test_noticing_another_device_moved_on(root, abs_server):
    sid = play(root)["session_id"]
    assert root.get(f"/api/play/{sid}/place").json()["moved"] is False

    # The phone listened on while this browser was paused.
    progress = abs_server.library.progress["u-root"][PHM]
    progress["currentTime"] = 20000.0
    progress["lastUpdate"] = int(time.time() * 1000) + 5000
    r = root.get(f"/api/play/{sid}/place").json()
    assert r["moved"] is True and r["progress"]["current_time"] == 20000.0

    root.post(f"/api/play/{sid}/save", json={"current_time": 20010, "time_listened": 10})
    assert root.get(f"/api/play/{sid}/place").json()["moved"] is False


def test_starting_forgets_sessions_left_open_for_days(root):
    old = play(root)["session_id"]
    with SessionLocal() as db:
        db.get(PlaySession, old).last_saved_at = 0
        db.commit()
    play(root, ARMADA)
    with SessionLocal() as db:
        assert db.get(PlaySession, old) is None
        assert db.query(PlaySession).count() == 1


def _session(**over):
    base = {
        "id": "s1",
        "libraryItemId": "i1",
        "displayTitle": "A Book",
        "duration": 30.0,
        "playMethod": 0,
        "audioTracks": [
            {"index": n, "ino": str(n), "startOffset": 10.0 * (n - 1), "duration": 10.0} for n in (1, 2, 3)
        ],
        "chapters": [],
    }
    return {**base, **over}


def test_files_become_chapters_when_a_book_has_none():
    s = playback.session_out(_session())
    assert [c["title"] for c in s["chapters"]] == ["Part 1", "Part 2", "Part 3"]
    assert s["chapters"][2] == {"start": 20.0, "end": 30.0, "title": "Part 3"}
    one = playback.session_out(_session(audioTracks=[{"index": 1, "ino": "7", "duration": 30.0}]))
    assert one["chapters"] == [{"start": 0.0, "end": 30.0, "title": "A Book"}]
    assert one["cover"] is None


def test_odd_file_ids_never_reach_an_address():
    with pytest.raises(AbsError):
        playback.session_out(_session(audioTracks=[{"index": 1, "ino": "../../etc", "duration": 3}]))
    with pytest.raises(AbsError):
        playback.session_out(
            _session(playMethod=2, audioTracks=[{"contentUrl": "/hls/s1/output.exe", "duration": 3}])
        )
    # Only the last part of a stream's address is used, under this session.
    s = playback.session_out(
        _session(playMethod=2, audioTracks=[{"contentUrl": "/hls/s1/../../x.m3u8", "duration": 3}])
    )
    assert s["tracks"][0]["url"] == "/api/play/s1/stream/x.m3u8"


def test_phone_gets_the_files_to_save(root):
    r = root.get(f"/api/items/{ARMADA}/saving")
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["item_id"] == ARMADA and s["title"] and s["author"]
    assert [t["url"] for t in s["tracks"]] == [f"/api/items/{ARMADA}/audio/{n}" for n in (100, 101, 102)]
    assert [t["file_id"] for t in s["tracks"]] == ["100", "101", "102"]
    assert [round(t["start_offset"], 2) for t in s["tracks"]] == [0, 14333.33, 28666.67]
    assert s["chapters"][0]["title"] == "Chapter 1"
    # The files themselves come through the same audio route the player uses.
    audio = root.get(s["tracks"][0]["url"])
    assert audio.status_code == 200 and audio.content == AUDIO_BYTES


def test_saving_needs_the_download_permission(kid):
    r = kid.get(f"/api/items/{PHM}/saving")
    assert r.status_code == 403
    assert "turned off for your account" in r.json()["detail"]


def test_saving_a_book_with_no_audio(root):
    r = root.get(f"/api/items/{RAMA}/saving")
    assert r.status_code == 409
    assert r.json()["detail"] == "This book has no audio to save."


def test_saving_list_uses_sizes_and_offsets_when_abs_sends_them():
    class Abs:
        def get(self, path, **params):
            return {
                "id": "li1",
                "media": {
                    "metadata": {"title": "T", "authors": [{"name": "A"}]},
                    "duration": 30.0,
                    "tracks": [
                        {
                            "index": 2,
                            "startOffset": 10.0,
                            "duration": 20.0,
                            "contentUrl": "/api/items/li1/file/22",
                            "metadata": {"size": 2000},
                        },
                        {
                            "index": 1,
                            "startOffset": 0.0,
                            "duration": 10.0,
                            "contentUrl": "/api/items/li1/file/11",
                            "metadata": {"size": 1000},
                        },
                    ],
                },
            }

    s = playback.for_saving(Abs(), "li1")
    assert [t["file_id"] for t in s["tracks"]] == ["11", "22"]
    assert s["size"] == 3000 and s["duration"] == 30.0
    assert [c["title"] for c in s["chapters"]] == ["Part 1", "Part 2"]


def test_offline_place_is_saved_when_nothing_newer(root):
    later = int(time.time() * 1000) + 60_000
    r = root.post(
        f"/api/items/{PHM}/place", json={"current_time": 20000, "duration": 58000, "listened_at": later}
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"saved": True, "progress": None}
    assert root.get(f"/api/items/{PHM}").json()["progress"]["current_time"] == 20000


def test_offline_place_loses_to_newer_listening(root):
    r = root.post(
        f"/api/items/{PHM}/place", json={"current_time": 20000, "duration": 58000, "listened_at": 1000}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["saved"] is False
    assert body["progress"]["current_time"] == 14500.0
    assert root.get(f"/api/items/{PHM}").json()["progress"]["current_time"] == 14500.0
