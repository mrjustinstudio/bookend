import time

from sqlalchemy import func, select

from bookend.auth import COOKIE
from bookend.config import settings
from bookend.db import SessionLocal
from bookend.models import Account, SignIn

from .conftest import KID, ROOT, client_for, sign_in


def _sign_in_count() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(SignIn))


def test_status_when_signed_out(client):
    assert client.get("/api/auth/status").json() == {"user": None, "first_run": False}
    assert client.get("/api/system/status").status_code == 401


def test_signs_in_with_the_audiobookshelf_account(app, abs_server):
    c = client_for(app)
    r = c.post("/api/auth/login", json={"username": "ROBIN", "password": "root password 1"})
    assert r.status_code == 200, r.text
    user = r.json()["user"]
    assert user["username"] == "Robin" and user["is_admin"] is True and user["can_download"] is True
    assert "token" not in r.json()  # browsers get the cookie only
    assert COOKIE in c.cookies
    assert c.get("/api/auth/status").json()["user"]["username"] == "Robin"
    # Bookend asked ABS for keys and passed on the visitor's address.
    headers = abs_server.calls_to("/login")[-1]
    assert headers["x-return-tokens"] == "true"
    assert headers["x-forwarded-for"] == "192.168.1.50"


def test_an_ordinary_user_is_not_an_admin(kid):
    user = kid.get("/api/auth/status").json()["user"]
    assert user["is_admin"] is False and user["can_download"] is False
    assert kid.get("/api/system/logs").status_code == 403


def test_the_audiobookshelf_keys_stay_on_the_server(app):
    c = client_for(app)
    r = c.post("/api/auth/login", json=ROOT)
    text = r.text + str(c.cookies)
    assert "refresh-" not in text and "old-never-expiring-key" not in text
    with SessionLocal() as db:
        row = db.scalar(select(SignIn))
        assert row.abs_refresh_token.startswith("refresh-")
        # Only a hash of the device's Bookend key is kept.
        assert row.token_hash != c.cookies[COOKIE] and len(row.token_hash) == 64


def test_one_account_per_audiobookshelf_user(app):
    sign_in(app, ROOT)
    sign_in(app, {"username": "robin", "password": "root password 1"})
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Account)) == 1
    assert _sign_in_count() == 2


def test_phones_get_a_key_and_send_it_as_bearer(app):
    c = client_for(app)
    r = c.post("/api/auth/login", json={**KID, "device": "Pixel 9", "want_token": True})
    token = r.json()["token"]
    phone = client_for(app)  # no cookie
    assert phone.get("/api/system/status").status_code == 401
    r = phone.get("/api/system/status", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(SignIn)).device == "Pixel 9"
    assert phone.get("/api/system/status", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_wrong_password(client):
    r = client.post("/api/auth/login", json={"username": "Robin", "password": "nope nope"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Wrong user name or password."
    r = client.post("/api/auth/login", json={"username": "nobody", "password": "nope nope"})
    assert r.status_code == 401
    assert client.post("/api/auth/login", json={"username": " ", "password": "x"}).status_code == 422


def test_inactive_audiobookshelf_user_cant_sign_in(client, abs_server):
    abs_server.active["u-kid"] = False
    assert client.post("/api/auth/login", json=KID).status_code == 401


def test_five_wrong_passwords_lock_out_that_address_only(app):
    bad = {"username": "Robin", "password": "wrong password"}
    c = client_for(app, "203.0.113.9")
    for _ in range(5):
        assert c.post("/api/auth/login", json=bad).status_code == 401
    r = c.post("/api/auth/login", json=ROOT)
    assert r.status_code == 429
    assert "Too many wrong passwords" in r.json()["detail"]
    assert int(r.headers["Retry-After"]) > 0
    sign_in(app, ROOT, ip="198.51.100.7")


def test_audiobookshelf_busy(client, abs_server):
    abs_server.busy = True
    r = client.post("/api/auth/login", json=ROOT)
    assert r.status_code == 429
    assert "Audiobookshelf has had too many sign-in tries" in r.json()["detail"]


def test_audiobookshelf_down(client, abs_server):
    abs_server.down = True
    r = client.post("/api/auth/login", json=ROOT)
    assert r.status_code == 502
    assert r.json()["detail"] == "Can't reach Audiobookshelf."


def test_old_audiobookshelf_is_explained(client, abs_server):
    abs_server.old_server = True
    r = client.post("/api/auth/login", json=ROOT)
    assert r.status_code == 502
    assert "2.26 or newer" in r.json()["detail"]


def test_sign_out_ends_it_here_and_in_audiobookshelf(root, abs_server):
    assert len(abs_server.refresh) == 1
    r = root.post("/api/auth/logout")
    assert r.status_code == 200
    assert COOKIE not in root.cookies
    assert root.get("/api/auth/status").json() == {"user": None, "first_run": False}
    assert _sign_in_count() == 0
    assert abs_server.refresh == {}  # ABS ended the refresh key too


def test_sign_out_when_audiobookshelf_is_down_still_signs_out(root, abs_server):
    abs_server.down = True
    assert root.post("/api/auth/logout").status_code == 200
    assert _sign_in_count() == 0


def test_me_checks_with_audiobookshelf_and_picks_up_changes(kid, abs_server):
    abs_server.can_download["u-kid"] = True
    abs_server.users["kid"]["type"] = "admin"
    user = kid.get("/api/auth/me").json()["user"]
    assert user["can_download"] is True and user["is_admin"] is True
    assert kid.get("/api/system/logs").status_code == 200


def test_an_expired_access_key_is_renewed(app, abs_server):
    abs_server.access_lifetime = 30  # inside Bookend's renewal margin
    c = sign_in(app, KID)
    first_refresh = next(iter(abs_server.refresh))
    assert c.get("/api/auth/me").status_code == 200
    assert abs_server.calls_to("/auth/refresh")[-1]["x-refresh-token"] == first_refresh
    assert abs_server.calls_to("/auth/refresh")[-1]["x-forwarded-for"] == "192.168.1.50"
    assert first_refresh not in abs_server.refresh  # rotated


def test_a_turned_down_access_key_is_renewed_once(kid, abs_server):
    abs_server.access.clear()  # ABS forgot the access key, the refresh key still works
    assert kid.get("/api/auth/me").status_code == 200
    assert len(abs_server.calls_to("/auth/refresh")) == 1


def test_ended_in_audiobookshelf_means_signed_out_here(kid, abs_server):
    abs_server.revoke_all("u-kid")
    r = kid.get("/api/auth/me")
    assert r.status_code == 401
    assert r.json()["detail"] == "Your sign-in has ended. Please sign in again."
    assert _sign_in_count() == 0
    assert kid.get("/api/auth/status").json() == {"user": None, "first_run": False}


def test_unused_devices_are_signed_out(kid, monkeypatch):
    with SessionLocal() as db:
        row = db.scalar(select(SignIn))
        row.last_used_at = int(time.time()) - settings.session_idle_days * 86400 - 5
        db.commit()
    assert kid.get("/api/auth/status").json() == {"user": None, "first_run": False}
    assert _sign_in_count() == 0


def test_change_password_signs_out_other_devices(app, abs_server):
    phone = sign_in(app, KID)
    web = sign_in(app, KID)
    other = sign_in(app, ROOT)
    r = web.post(
        "/api/auth/password", json={"current_password": "kid password 1", "new_password": "a brand new one"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["signed_out_devices"] == 1
    assert abs_server.users["kid"]["password"] == "a brand new one"
    assert web.get("/api/auth/me").status_code == 200  # this one still works with ABS
    assert phone.get("/api/auth/status").json() == {"user": None, "first_run": False}
    assert other.get("/api/auth/status").json()["user"]["username"] == "Robin"
    assert sign_in(app, {"username": "kid", "password": "a brand new one"})


def test_change_password_when_audiobookshelf_ends_every_sign_in(kid, abs_server):
    abs_server.end_all_on_password_change = True
    r = kid.post(
        "/api/auth/password", json={"current_password": "kid password 1", "new_password": "a brand new one"}
    )
    assert r.status_code == 200, r.text
    assert kid.get("/api/auth/me").status_code == 200  # signed in again with the new password


def test_change_password_checks(kid, abs_server):
    r = kid.post(
        "/api/auth/password", json={"current_password": "wrong one!", "new_password": "a brand new one"}
    )
    assert r.status_code == 400
    assert r.json()["detail"] == "Your current password isn't right."
    for new in ("short", "KID", "        ", "kid password 1"):
        r = kid.post("/api/auth/password", json={"current_password": "kid password 1", "new_password": new})
        assert r.status_code == 422, new
    assert abs_server.users["kid"]["password"] == "kid password 1"


def test_guests_cant_change_their_password(app):
    guest = sign_in(app, {"username": "guest", "password": "guest password"})
    r = guest.post(
        "/api/auth/password", json={"current_password": "guest password", "new_password": "a brand new one"}
    )
    assert r.status_code == 403
