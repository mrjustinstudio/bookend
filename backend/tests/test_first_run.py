"""A new Bookend lets only an Audiobookshelf admin sign in first, so whoever runs
the server sets it up before anyone else uses it. Servers people already use
don't change."""

from bookend import models
from bookend.db import SessionLocal
from bookend.services.signin import FIRST_RUN

from .conftest import KID, ROOT, client_for, sign_in


def test_a_new_server_says_an_admin_signs_in_first(brand_new, client):
    assert client.get("/api/auth/status").json() == {"user": None, "first_run": True}


def test_only_an_admin_may_be_first(brand_new, app):
    with client_for(app) as c:
        r = c.post("/api/auth/login", json=KID)
        assert r.status_code == 403
        assert r.json()["detail"] == FIRST_RUN
        assert "bookend_session" not in c.cookies
        assert c.get("/api/auth/status").json() == {"user": None, "first_run": True}
        assert c.get("/api/auth/me").status_code == 401
    with SessionLocal() as db:
        assert db.query(models.Account).count() == 0


def test_after_the_admin_everyone_may_sign_in(brand_new, app):
    root = sign_in(app, ROOT)
    assert root.get("/api/auth/status").json()["first_run"] is False
    with client_for(app) as c:
        assert c.get("/api/auth/status").json() == {"user": None, "first_run": False}
        assert c.post("/api/auth/login", json=KID).status_code == 200


def test_being_turned_away_isnt_a_wrong_password(brand_new, app):
    # Ten wrong passwords per user name close signing in for 15 minutes; these don't count.
    with client_for(app) as c:
        for _ in range(12):
            assert c.post("/api/auth/login", json=KID).status_code == 403
    sign_in(app, ROOT)
    with client_for(app) as c:
        assert c.post("/api/auth/login", json=KID).status_code == 200


def test_a_server_someone_already_signed_in_to_is_unchanged(brand_new, app):
    # Even when that someone isn't an admin (a server set up before this rule).
    with SessionLocal() as db:
        db.add(models.Account(abs_user_id="u-kid", username="kid", abs_type="user"))
        db.commit()
    with client_for(app) as c:
        assert c.get("/api/auth/status").json() == {"user": None, "first_run": False}
        assert c.post("/api/auth/login", json=KID).status_code == 200


def test_a_wrong_password_on_a_new_server_is_still_wrong(brand_new, app):
    with client_for(app) as c:
        r = c.post("/api/auth/login", json={**KID, "password": "not it"})
        assert r.status_code == 401
