"""Linking a TV with a short code, and signing devices out from the website."""

from sqlalchemy import func, select

from bookend.auth import COOKIE
from bookend.db import SessionLocal
from bookend.models import SignIn
from bookend.services import tv_link
from bookend.services.tv_link import TvLinks

from .conftest import KID, ROOT, client_for, sign_in

TV_IP = "192.168.1.77"


def _sign_ins() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(SignIn))


def _tv_start(app, device="Living Room Apple TV"):
    tv = client_for(app, TV_IP)
    r = tv.post("/api/auth/tv/start", json={"device": device})
    assert r.status_code == 200, r.text
    return tv, r.json()


def test_a_tv_gets_a_short_code_and_a_secret(app):
    _, body = _tv_start(app)
    code = body["code"]
    assert len(code) == 9 and code[4] == "-"
    assert all(c in tv_link.ALPHABET for c in code.replace("-", ""))
    assert len(body["secret"]) > 30
    assert body["expires_in"] == 600 and body["interval"] == 5


def test_linking_signs_the_tv_in_with_its_own_key(app, abs_server):
    tv, body = _tv_start(app)
    assert tv.post("/api/auth/tv/poll", json={"secret": body["secret"]}).json() == {"state": "waiting"}

    kid = sign_in(app, KID)
    typed = body["code"].replace("-", " ").lower()  # however it's typed
    r = kid.post("/api/auth/tv/link", json={"code": typed, "password": KID["password"]})
    assert r.status_code == 200, r.text
    assert r.json() == {"device": "Living Room Apple TV"}

    r = tv.post("/api/auth/tv/poll", json={"secret": body["secret"]})
    assert r.status_code == 200
    linked = r.json()
    assert linked["state"] == "linked" and linked["user"]["username"] == "kid"
    token = linked["token"]
    assert "refresh-" not in r.text  # Audiobookshelf's keys stay on the server

    # The TV's key works on its own, as a device of its own.
    me = tv.get("/api/auth/status", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["user"]["username"] == "kid"
    with SessionLocal() as db:
        names = sorted(r.device or "" for r in db.scalars(select(SignIn)))
    assert names == ["", "Living Room Apple TV"]
    assert len(abs_server.refresh) == 2  # its own Audiobookshelf keys

    # The key is handed over once; the code is used up.
    assert tv.post("/api/auth/tv/poll", json={"secret": body["secret"]}).status_code == 410
    r = kid.post("/api/auth/tv/link", json={"code": body["code"], "password": KID["password"]})
    assert r.status_code == 404


def test_a_wrong_password_doesnt_link_and_doesnt_sign_you_out(app):
    tv, body = _tv_start(app)
    kid = sign_in(app, KID)
    r = kid.post("/api/auth/tv/link", json={"code": body["code"], "password": "not it at all"})
    assert r.status_code == 400
    assert r.json()["detail"] == "That password isn't right."
    assert kid.get("/api/auth/status").json()["user"]["username"] == "kid"
    assert tv.post("/api/auth/tv/poll", json={"secret": body["secret"]}).json() == {"state": "waiting"}
    assert _sign_ins() == 1


def test_wrong_codes_count_toward_the_sign_in_limit(app):
    _tv_start(app)
    kid = sign_in(app, KID, ip="203.0.113.9")
    for _ in range(5):
        r = kid.post("/api/auth/tv/link", json={"code": "BBBB-BBBB", "password": KID["password"]})
        assert r.status_code == 404
        assert "isn't right, or it has run out" in r.json()["detail"]
    r = kid.post("/api/auth/tv/link", json={"code": "BBBB-BBBB", "password": KID["password"]})
    assert r.status_code == 429


def test_linking_needs_you_signed_in_and_both_boxes_filled(app, client):
    _, body = _tv_start(app)
    r = client.post("/api/auth/tv/link", json={"code": body["code"], "password": KID["password"]})
    assert r.status_code == 401
    kid = sign_in(app, KID)
    assert kid.post("/api/auth/tv/link", json={"code": " - ", "password": "x"}).status_code == 422
    assert kid.post("/api/auth/tv/link", json={"code": body["code"], "password": ""}).status_code == 422


def test_a_tv_links_to_whoever_types_the_code(app):
    tv, body = _tv_start(app)
    root = sign_in(app, ROOT)
    assert root.post(
        "/api/auth/tv/link", json={"code": body["code"], "password": ROOT["password"]}
    ).is_success
    linked = tv.post("/api/auth/tv/poll", json={"secret": body["secret"]}).json()
    assert linked["user"]["username"] == "Robin" and linked["user"]["is_admin"] is True


def test_unknown_secrets_and_audiobookshelf_down(app, abs_server):
    tv, body = _tv_start(app)
    assert tv.post("/api/auth/tv/poll", json={"secret": "nope"}).status_code == 410
    assert tv.post("/api/auth/tv/poll", json={"secret": ""}).status_code == 422
    kid = sign_in(app, KID)
    abs_server.down = True
    r = kid.post("/api/auth/tv/link", json={"code": body["code"], "password": KID["password"]})
    assert r.status_code == 502
    abs_server.down = False
    # That try wasn't counted, and the code still works.
    assert kid.post("/api/auth/tv/link", json={"code": body["code"], "password": KID["password"]}).is_success


def test_one_address_can_only_wait_with_a_few_codes(app):
    for _ in range(tv_link.MAX_WAITING_PER_ADDRESS):
        _tv_start(app)
    r = client_for(app, TV_IP).post("/api/auth/tv/start", json={})
    assert r.status_code == 429
    assert client_for(app, "192.168.1.78").post("/api/auth/tv/start", json={}).is_success


def test_device_names_are_tidied():
    assert tv_link.tidy_device(None) == "TV"
    assert tv_link.tidy_device("  Den\x00 TV\n ") == "Den TV"
    assert len(tv_link.tidy_device("x" * 500)) == tv_link.DEVICE_NAME_MAX
    assert tv_link.tidy_code(" bcdf-23 45 ") == "BCDF2345"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_codes_run_out_after_ten_minutes():
    clock = Clock()
    links = TvLinks(clock=clock)
    secret, code = links.start("TV", "1.2.3.4")
    clock.now += tv_link.LINK_SECONDS - 1
    assert links.find(code) is not None
    clock.now += 2
    assert links.find(code) is None
    assert links.collect(secret) == ("gone", None)
    assert links.link(code, "key", "kid") is False


def test_a_linked_tv_that_never_comes_back_is_signed_out_again():
    clock = Clock()
    links = TvLinks(clock=clock)
    secret, code = links.start("TV", "1.2.3.4")
    assert links.link(code, "the-key", "kid") is True
    assert links.uncollected() == []
    clock.now += 61  # a linked TV has a minute to come for its key
    assert links.collect(secret) == ("gone", None)
    assert links.uncollected() == ["the-key"]
    assert links.uncollected() == []


def test_lost_links_are_signed_out_on_the_server(app, abs_server):
    clock = Clock()
    app.state.tv_links = TvLinks(clock=clock)
    tv, body = _tv_start(app)
    kid = sign_in(app, KID)
    assert kid.post("/api/auth/tv/link", json={"code": body["code"], "password": KID["password"]}).is_success
    assert _sign_ins() == 2
    clock.now += 120
    _tv_start(app)  # any TV call tidies up
    assert _sign_ins() == 1
    assert len(abs_server.refresh) == 1


def test_your_devices_and_signing_one_out(app, abs_server):
    phone = client_for(app)
    token = phone.post("/api/auth/login", json={**KID, "device": "Pixel 9", "want_token": True}).json()[
        "token"
    ]
    browser = sign_in(app, KID)
    root = sign_in(app, ROOT)

    listed = browser.get("/api/auth/devices").json()["devices"]
    assert [(d["name"], d["this_device"]) for d in listed] in (
        [("Pixel 9", False), (None, True)],
        [(None, True), ("Pixel 9", False)],
    )
    assert all(isinstance(d["last_used_at"], int) for d in listed)
    phone_id = next(d["id"] for d in listed if d["name"] == "Pixel 9")
    # Someone else's devices aren't in your list, and you can't sign them out.
    assert len(root.get("/api/auth/devices").json()["devices"]) == 1
    assert root.post(f"/api/auth/devices/{phone_id}/sign-out").status_code == 404

    r = browser.post(f"/api/auth/devices/{phone_id}/sign-out")
    assert r.json() == {"ok": True, "this_device": False}
    bearer = {"Authorization": f"Bearer {token}"}
    assert phone.get("/api/system/status", headers=bearer).status_code == 401
    assert browser.get("/api/auth/status").json()["user"]["username"] == "kid"

    this_id = browser.get("/api/auth/devices").json()["devices"][0]["id"]
    r = browser.post(f"/api/auth/devices/{this_id}/sign-out")
    assert r.json()["this_device"] is True
    assert COOKIE not in browser.cookies
    assert browser.get("/api/auth/status").json() == {"user": None, "first_run": False}
    assert len(abs_server.refresh) == 1  # only root's is left
