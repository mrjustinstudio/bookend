import logging

import pytest
from sqlalchemy import select

from bookend.db import SessionLocal
from bookend.models import Account, ComicProgress, SignIn

from .conftest import KID, client_for, sign_in
from .fake_kavita import KEY as KAVITA_KEY
from .fake_library import AUDIO, EBOOKS

NEW_PASSWORD = "new kid password 2"


@pytest.fixture
def admin_key(root, abs_server):
    r = root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")})
    assert r.status_code == 200, r.text


def test_users_need_the_admin_key(root):
    r = root.get("/api/admin/users")
    assert r.status_code == 503
    assert "under Admin, Connections" in r.json()["detail"]


def test_only_admins(kid, client):
    assert kid.get("/api/admin/users").status_code == 403
    assert (
        kid.post("/api/admin/users", json={"username": "x", "password": "long enough 1"}).status_code == 403
    )
    assert client.delete("/api/admin/users/u-kid").status_code == 401


def test_the_list_shows_people_without_their_old_abs_keys(root, admin_key):
    r = root.get("/api/admin/users")
    assert r.status_code == 200
    assert "legacy-key" not in r.text
    people = {p["username"]: p for p in r.json()["users"]}
    assert [p["username"] for p in r.json()["users"]] == ["Robin", "kid", "guest"]
    assert people["Robin"]["type"] == "root" and people["Robin"]["libraries"] is None
    assert people["Robin"]["comics"] is True and people["Robin"]["uses_bookend"] is True
    assert people["kid"]["libraries"] == [AUDIO] and people["kid"]["comics"] is False
    assert people["kid"]["can_download"] is False and people["kid"]["uses_bookend"] is False
    names = {lib["name"] for lib in r.json()["libraries"]}
    assert names == {"Audiobooks", "eBooks", "Podcasts"}


def test_adding_someone(root, admin_key, app, abs_server, caplog):
    body = {
        "username": "nana",
        "password": "nana password 1",
        "can_download": True,
        "libraries": [AUDIO, EBOOKS],
        "comics": True,
    }
    with caplog.at_level(logging.INFO):
        r = root.post("/api/admin/users", json=body)
    assert r.status_code == 200, r.text
    nana = r.json()
    assert nana["type"] == "user" and nana["is_active"] is True
    assert nana["libraries"] == [AUDIO, EBOOKS] and nana["comics"] is True and nana["can_download"] is True
    assert "nana password 1" not in caplog.text
    assert nana["kinds"] == ["audiobooks", "ebooks", "podcasts", "comics"]
    # She can sign in straight away, sees comics (once Kavita is connected)
    # and only her libraries.
    c = sign_in(app, {"username": "nana", "password": "nana password 1"})
    me = c.get("/api/auth/status").json()["user"]
    assert me["sees_comics"] is False and me["kinds"] == ["audiobooks", "ebooks", "podcasts"]
    assert root.put("/api/admin/connections/kavita", json={"key": KAVITA_KEY}).status_code == 200
    me = c.get("/api/auth/status").json()["user"]
    assert me["sees_comics"] is True and me["can_download"] is True
    assert me["kinds"] == ["audiobooks", "ebooks", "podcasts", "comics"]
    libs = {lib["name"] for lib in c.get("/api/libraries").json()}
    assert libs == {"Audiobooks", "eBooks"}


def test_adding_checks_first(root, admin_key):
    r = root.post("/api/admin/users", json={"username": "kid", "password": "kid password 9"})
    assert r.status_code == 400
    assert r.json()["detail"] == "That user name is taken."
    r = root.post("/api/admin/users", json={"username": "nana", "password": "short"})
    assert r.status_code == 422
    r = root.post("/api/admin/users", json={"username": "na na", "password": "nana password 1"})
    assert r.status_code == 422
    r = root.post(
        "/api/admin/users", json={"username": "nana", "password": "nana password 1", "type": "root"}
    )
    assert r.status_code == 422


def test_changing_someone(root, admin_key, app, abs_server):
    kid = sign_in(app, KID)
    r = root.patch(
        "/api/admin/users/u-kid",
        json={"libraries": None, "can_download": True, "comics": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["libraries"] is None and r.json()["can_download"] and r.json()["comics"]
    assert {lib["name"] for lib in kid.get("/api/libraries").json()} == {"Audiobooks", "eBooks"}
    # Back to one library.
    r = root.patch("/api/admin/users/u-kid", json={"libraries": [EBOOKS]})
    assert r.json()["libraries"] == [EBOOKS]
    # Comics alone are Bookend's own choice; ABS isn't changed.
    r = root.patch("/api/admin/users/u-kid", json={"comics": False})
    assert r.status_code == 200 and r.json()["comics"] is False
    assert kid.get("/api/auth/status").json()["user"]["sees_comics"] is False
    assert kid.get("/api/comics/libraries").status_code == 403


def test_a_new_password_signs_them_out(root, admin_key, app):
    kid = sign_in(app, KID)
    r = root.patch("/api/admin/users/u-kid", json={"password": NEW_PASSWORD})
    assert r.status_code == 200
    assert kid.get("/api/auth/status").json()["user"] is None
    sign_in(app, {"username": "kid", "password": NEW_PASSWORD})


def test_turning_someone_off(root, admin_key, app):
    kid = sign_in(app, KID)
    r = root.patch("/api/admin/users/u-kid", json={"is_active": False})
    assert r.json()["is_active"] is False
    assert kid.get("/api/auth/status").json()["user"] is None
    r = client_for(app).post("/api/auth/login", json=KID)
    assert r.status_code == 401


def test_admins_cant_lock_themselves_out(root, admin_key):
    r = root.patch("/api/admin/users/u-root", json={"is_active": False})
    assert r.status_code == 422
    r = root.patch("/api/admin/users/u-root", json={"type": "user"})
    assert r.status_code == 422
    r = root.delete("/api/admin/users/u-root")
    assert r.status_code == 422
    assert "Delete my account" in r.json()["detail"]


def test_removing_someone(root, admin_key, app, abs_server):
    kid = sign_in(app, KID)
    with SessionLocal() as db:
        account = db.scalar(select(Account).where(Account.abs_user_id == "u-kid"))
        db.add(
            ComicProgress(account_id=account.id, chapter_id=1, series_id=1, series_name="S", page=1, pages=9)
        )
        db.commit()
    r = root.delete("/api/admin/users/u-kid")
    assert r.status_code == 200
    assert "kid" not in abs_server.users
    assert kid.get("/api/auth/status").json()["user"] is None
    with SessionLocal() as db:
        assert db.scalar(select(Account).where(Account.abs_user_id == "u-kid")) is None
        assert db.scalars(select(ComicProgress)).all() == []
    assert root.delete("/api/admin/users/u-kid").status_code == 404


def test_deleting_your_own_account(root, admin_key, app, abs_server):
    kid = sign_in(app, KID)
    r = kid.post("/api/me/delete", json={"password": "wrong password"})
    assert r.status_code == 400
    assert r.json()["detail"] == "That password isn't right."
    assert "kid" in abs_server.users
    r = kid.post("/api/me/delete", json={"password": KID["password"]})
    assert r.status_code == 200, r.text
    assert "kid" not in abs_server.users
    assert kid.get("/api/auth/status").json()["user"] is None
    with SessionLocal() as db:
        assert db.scalar(select(Account).where(Account.abs_user_id == "u-kid")) is None
        assert db.scalars(select(SignIn)).all() != []  # root is still signed in


def test_the_root_account_cant_delete_itself(root, admin_key):
    r = root.post("/api/me/delete", json={"password": "anything"})
    assert r.status_code == 403
    assert "root account" in r.json()["detail"]


def test_deleting_your_account_needs_the_admin_key(kid):
    r = kid.post("/api/me/delete", json={"password": KID["password"]})
    assert r.status_code == 503
    assert "under Admin, Connections" in r.json()["detail"]
