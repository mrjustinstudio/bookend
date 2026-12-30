"""When the database can't be used, Bookend stays up and every page says why
instead of stopping with a log line (bookend/blocked.py, DESIGN-RULES A7.5)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from bookend import __version__, blocked, migrations
from bookend.db import engine
from bookend.services import backups

T = 1798761600  # 2027-01-01, midnight UTC


def set_database_version(number: int) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"PRAGMA user_version = {int(number)}"))


def database_version() -> int:
    with engine.connect() as conn:
        return int(conn.execute(text("PRAGMA user_version")).scalar())


@pytest.fixture
def put_back():
    """Every test here changes the shared database's number; the next test
    needs it back."""
    yield
    set_database_version(migrations.LATEST)


def test_a_database_from_a_newer_bookend_shows_a_page_and_is_left_untouched(app, put_back):
    saved = backups.make("before-upgrade", T)
    set_database_version(migrations.LATEST + 2)
    with TestClient(app) as c:
        assert app.state.blocked.code == "database_too_new"
        page = c.get("/")
        assert page.status_code == 503
        assert page.headers["content-type"].startswith("text/html")
        assert page.headers["cache-control"] == "no-store"
        # Still the safe page rules: no scripts from anywhere but Bookend, and
        # no inline style but the page's own (allowed by its hash).
        policy = page.headers["content-security-policy"]
        assert "script-src 'self'" in policy and "unsafe" not in policy
        assert "style-src 'self' blob: 'sha256-" in policy
        words = page.text
        assert "Bookend can&#x27;t open this database" in words
        assert f"database version {migrations.LATEST + 2}" in words
        assert f"Bookend {__version__}" in words and "left the database untouched" in words
        assert "before-upgrade.zip" in words and blocked._when(saved["created"]) in words
        assert "<script" not in words
        # Any page address shows it, under any path.
        assert c.get("/library/some-book").status_code == 503
        # The API says the same in its answer, for the phone and TV apps.
        r = c.get("/api/auth/status")
        assert r.status_code == 503
        assert r.json()["code"] == "database_too_new" and "made by a newer Bookend" in r.json()["detail"]
        assert c.post("/api/auth/login", json={"username": "x", "password": "y"}).status_code == 503
        # Health checks see it isn't working.
        health = c.get("/api/system/health")
        assert health.status_code == 503 and health.json() == {"ok": False, "version": __version__}
    assert database_version() == migrations.LATEST + 2
    assert [b["name"] for b in backups.list_all()] == [saved["name"]]


def test_without_a_backup_the_page_says_where_backups_are(app, put_back):
    set_database_version(migrations.LATEST + 1)
    with TestClient(app) as c:
        words = c.get("/").text
    assert "Backups are in the backups folder" in words


def test_when_the_backup_before_an_upgrade_fails_nothing_is_upgraded(app, put_back, monkeypatch):
    def no_room(kind: str = "manual", now: float | None = None) -> dict:
        raise OSError(28, "No space left on device <here>")

    monkeypatch.setattr(backups, "make", no_room)
    set_database_version(migrations.LATEST - 1)
    with TestClient(app) as c:
        assert app.state.blocked.code == "backup_failed"
        page = c.get("/")
        assert page.status_code == 503
        assert "didn&#x27;t upgrade its database" in page.text
        assert f"from version {migrations.LATEST - 1} to {migrations.LATEST}" in page.text
        assert "Show details" in page.text and "No space left on device &lt;here&gt;" in page.text
        r = c.get("/api/auth/status")
        assert r.status_code == 503 and r.json()["code"] == "backup_failed"
    assert database_version() == migrations.LATEST - 1


def test_an_up_to_date_database_starts_as_usual(app):
    with TestClient(app) as c:
        assert app.state.blocked is None
        assert c.get("/api/auth/status").status_code == 200
