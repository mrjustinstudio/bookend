"""A fresh install still asks for sign-in after a restart
(security-and-quality-pass.md).

Bookend is started for real, the way the container starts it
(bookend.main.run), three times on one data folder, with the tests' stand-in
Audiobookshelf on a real port. Before anyone signs in, every start is a fresh
install: signed out, every guarded route says 401, and only an Audiobookshelf
admin may sign in first. After the admin has signed in and Bookend starts
again, signed out still means 401; only the admin's own key gets in.
"""

from __future__ import annotations

import httpx
import pytest

from .real_start import RealBookend, fake_abs_server

ROBIN = {"username": "Robin", "password": "root password 1", "device": "Restart test", "want_token": True}
KID = {"username": "kid", "password": "kid password 1", "device": "Restart test"}
GUARDED = ("/api/collections", "/api/admin/users", "/api/me/kindle")


@pytest.fixture
def abs_url():
    with fake_abs_server() as url:
        yield url


@pytest.fixture
def bookend(tmp_path, abs_url):
    real = RealBookend(tmp_path, abs_url)
    yield real
    real.stop()


def _signed_out(bookend: RealBookend) -> dict:
    """What someone who never signed in gets: the sign-in status, and every
    guarded route's answer."""
    with httpx.Client(base_url=bookend.url, timeout=10) as c:
        status = c.get("/api/auth/status").json()
        return {
            "user": status["user"],
            "first_run": status["first_run"],
            **{p: c.get(p).status_code for p in GUARDED},
        }


def test_a_fresh_install_still_asks_for_sign_in_after_a_restart(bookend):
    bookend.start()
    fresh = {"user": None, "first_run": True, **dict.fromkeys(GUARDED, 401)}
    assert _signed_out(bookend) == fresh

    bookend.restart()
    assert _signed_out(bookend) == fresh
    # Still a fresh install: only an Audiobookshelf admin may sign in first.
    with httpx.Client(base_url=bookend.url, timeout=10) as c:
        r = c.post("/api/auth/login", json=KID)
        assert r.status_code == 403 and "isn't set up yet" in r.json()["detail"]

    with httpx.Client(base_url=bookend.url, timeout=10) as c:
        r = c.post("/api/auth/login", json=ROBIN)
        assert r.status_code == 200, r.text
        token = r.json()["token"]

    bookend.restart()
    assert _signed_out(bookend) == {"user": None, "first_run": False, **dict.fromkeys(GUARDED, 401)}
    with httpx.Client(base_url=bookend.url, timeout=10, headers={"Authorization": f"Bearer {token}"}) as c:
        assert c.get("/api/auth/status").json()["user"]["username"] == "Robin"
        assert c.get("/api/collections").status_code == 200
