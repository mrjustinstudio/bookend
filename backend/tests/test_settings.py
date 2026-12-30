import json

from bookend.db import SessionLocal
from bookend.models import AccountSettings

from .conftest import KID, sign_in
from .fake_library import ARMADA, PHM

DEFAULTS = {
    "speed": 1.0,
    "speed_step": 0.1,
    "remember_speed_per_book": True,
    "rewind_seconds": 10,
    "forward_seconds": 30,
    "double_tap_forward_seconds": 30,
    "double_tap_back_seconds": 10,
    "restart_chapter_after_seconds": 3,
    "headphone_buttons": "skip",
    "sleep_minutes": [5, 10, 15, 30, 45, 60],
    "sleep_fade_seconds": 30,
    "save_every_seconds": 15,
}
BROWSER = {"mime_types": ["audio/mpeg"], "can_play_hls": True}
READER = {
    "font": "book",
    "text_size": 100,
    "line_spacing": 1.5,
    "margins": "medium",
    "theme": "dark",
    "warmth": 0,
    "dim": 0,
    "layout": "pages",
    "comic_fit": "screen",
    "comic_direction": "auto",
    "comic_spread": "auto",
}


def test_everyone_starts_with_the_designs_amounts(root):
    r = root.get("/api/me/settings").json()
    assert r == {"player": DEFAULTS, "player_defaults": DEFAULTS, "reader": READER, "reader_defaults": READER}


def test_settings_need_sign_in(client):
    assert client.get("/api/me/settings").status_code == 401
    assert client.patch("/api/me/settings", json={"player": {"speed": 2}}).status_code == 401


def test_changing_some_settings_keeps_the_rest(root):
    r = root.patch(
        "/api/me/settings", json={"player": {"rewind_seconds": 15, "headphone_buttons": "chapter"}}
    )
    assert r.status_code == 200
    player = r.json()["player"]
    assert player["rewind_seconds"] == 15 and player["headphone_buttons"] == "chapter"
    assert player["forward_seconds"] == 30
    root.patch("/api/me/settings", json={"player": {"forward_seconds": 45}})
    player = root.get("/api/me/settings").json()["player"]
    assert (player["rewind_seconds"], player["forward_seconds"]) == (15, 45)


def test_settings_follow_the_person_to_every_device(app, root):
    root.patch("/api/me/settings", json={"player": {"speed": 1.5, "sleep_minutes": [20, 5, 5]}})
    phone = sign_in(app, {"username": "Robin", "password": "root password 1"}, ip="192.168.1.60")
    player = phone.get("/api/me/settings").json()["player"]
    assert player["speed"] == 1.5
    assert player["sleep_minutes"] == [5, 20]  # sorted, each once


def test_each_person_has_their_own(app, root):
    root.patch("/api/me/settings", json={"player": {"rewind_seconds": 20}})
    kid = sign_in(app, KID)
    assert kid.get("/api/me/settings").json()["player"]["rewind_seconds"] == 10


def test_settings_stay_in_their_ranges(root):
    cases = {
        "speed": (3.5, "Speed: Input should be less than or equal to 3"),
        "speed_step": (0.3, "Speed steps:"),
        "rewind_seconds": (2, "Rewind button: Input should be greater than or equal to 5"),
        "forward_seconds": (500, "Skip-forward button:"),
        "double_tap_forward_seconds": (
            3,
            "Double-tap right side: Use 0 to turn it off, or at least 5 seconds.",
        ),
        "double_tap_back_seconds": (61, "Double-tap left side:"),
        "restart_chapter_after_seconds": (31, "Previous chapter restarts the chapter after:"),
        "headphone_buttons": ("shuffle", "Headphone next/previous:"),
        "sleep_minutes": ([0], "Sleep timer choices: Sleep timer choices are 1 to 480 minutes."),
        "sleep_fade_seconds": (-1, "Sleep timer fade-out:"),
        "save_every_seconds": (1, "Save your place every:"),
    }
    for key, (value, message) in cases.items():
        r = root.patch("/api/me/settings", json={"player": {key: value}})
        assert r.status_code == 422, key
        assert r.json()["detail"].startswith(message), (key, r.json())
    r = root.patch("/api/me/settings", json={"player": {"sleep_minutes": list(range(1, 10))}})
    assert r.status_code == 422
    r = root.patch("/api/me/settings", json={"player": {"volume": 11}})
    assert r.json()["detail"] == "Bookend has no setting called volume."
    assert root.get("/api/me/settings").json()["player"] == DEFAULTS  # nothing was saved


def test_double_taps_can_be_turned_off(root):
    r = root.patch(
        "/api/me/settings", json={"player": {"double_tap_forward_seconds": 0, "double_tap_back_seconds": 0}}
    )
    assert r.status_code == 200


def test_reset_to_defaults(root):
    root.patch("/api/me/settings", json={"player": {"rewind_seconds": 20}})
    assert root.delete("/api/me/settings").json()["player"] == DEFAULTS
    assert root.get("/api/me/settings").json()["player"] == DEFAULTS


def test_saved_values_that_no_longer_fit_fall_back(root):
    root.patch("/api/me/settings", json={"player": {"rewind_seconds": 20}})
    with SessionLocal() as db:
        row = db.query(AccountSettings).one()
        row.player = json.dumps({"rewind_seconds": 20, "forward_seconds": 9999, "old_setting": 1})
        db.commit()
    player = root.get("/api/me/settings").json()["player"]
    assert player["rewind_seconds"] == 20 and player["forward_seconds"] == 30


def test_books_start_at_their_own_speed(root):
    def start(item):
        return root.post(f"/api/items/{item}/play", json=BROWSER).json()

    assert start(PHM)["speed"] == 1.0
    root.patch("/api/me/settings", json={"player": {"speed": 1.2}})
    assert start(PHM)["speed"] == 1.2
    assert root.put(f"/api/items/{PHM}/speed", json={"speed": 1.75}).json() == {"speed": 1.75}
    assert start(PHM)["speed"] == 1.75
    assert start(ARMADA)["speed"] == 1.2  # other books: the usual speed
    root.patch("/api/me/settings", json={"player": {"remember_speed_per_book": False}})
    assert start(PHM)["speed"] == 1.2


def test_book_speed_stays_in_range(root):
    assert root.put(f"/api/items/{PHM}/speed", json={"speed": 4}).status_code == 422
    assert root.put("/api/items/bad id/speed", json={"speed": 1}).status_code in (404, 422)


def test_reader_settings(root):
    r = root.patch(
        "/api/me/settings", json={"reader": {"theme": "sepia", "text_size": 120, "line_spacing": 1.75}}
    )
    assert r.status_code == 200
    reader = r.json()["reader"]
    assert (reader["theme"], reader["text_size"], reader["line_spacing"]) == ("sepia", 120, 1.75)
    assert r.json()["player"] == DEFAULTS
    for key, value, message in [
        ("theme", "neon", "Theme:"),
        ("warmth", 101, "Warmth:"),
        ("dim", 90, "Dim:"),
        ("dim", -1, "Dim:"),
        ("text_size", 300, "Text size:"),
        ("line_spacing", 0.5, "Line spacing:"),
        ("layout", "flip", "Turning pages:"),
        ("comic_fit", "zoom", "Fit comic pages:"),
        ("comic_direction", "up", "Comic page order:"),
        ("comic_spread", "three", "Comic pages at a time:"),
    ]:
        r = root.patch("/api/me/settings", json={"reader": {key: value}})
        assert r.status_code == 422 and r.json()["detail"].startswith(message), key
    assert root.patch("/api/me/settings", json={"reader": {"speed": 2}}).json()["detail"] == (
        "Bookend has no setting called speed."
    )


def test_reading_themes_warmth_and_dim(root):
    for theme in ("light", "sepia", "dark", "black", "eink", "night"):
        r = root.patch("/api/me/settings", json={"reader": {"theme": theme}})
        assert r.status_code == 200 and r.json()["reader"]["theme"] == theme
    r = root.patch("/api/me/settings", json={"reader": {"warmth": 60, "dim": 80}})
    assert (r.json()["reader"]["warmth"], r.json()["reader"]["dim"]) == (60, 80)
    # Only what was sent changes.
    assert r.json()["reader"]["theme"] == "night"


def test_nothing_is_saved_unless_everything_fits(root):
    r = root.patch("/api/me/settings", json={"player": {"rewind_seconds": 20}, "reader": {"theme": "neon"}})
    assert r.status_code == 422
    assert root.get("/api/me/settings").json()["player"]["rewind_seconds"] == 10


def test_reset_one_group(root):
    root.patch("/api/me/settings", json={"player": {"rewind_seconds": 20}, "reader": {"theme": "light"}})
    r = root.delete("/api/me/settings?group=reader").json()
    assert r["reader"] == READER and r["player"]["rewind_seconds"] == 20
    assert root.delete("/api/me/settings?group=other").status_code == 422
