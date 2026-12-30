"""A real 0.9.0 database upgrades to this version when Bookend starts: backed up first, every
numbered step run (to database version 7), and what 0.9.0 kept still there.

Bookend is started for real (bookend.main.run, as the container starts it) on a data folder
that holds the database Bookend 0.9.0 made (tests/fixtures/bookend-0.9.0.sql: its 18 tables,
with made-up rows), with the stand-in Audiobookshelf behind a real port.
"""

from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import httpx
import pytest

from bookend import __version__, migrations

from .real_start import RealBookend, fake_abs_server
from .test_migrations import OLD

ROBIN = {"username": "Robin", "password": "root password 1", "device": "Upgrade test", "want_token": True}
KID = {"username": "kid", "password": "kid password 1", "device": "Upgrade test", "want_token": True}
# 0.9.0's own tables, as that version's models.py has them.
TABLES_090 = {
    "account_settings", "accounts", "book_descriptions", "book_speeds", "collection_rules",
    "comic_progress", "connections", "match_books", "match_changes", "personal_collection_items",
    "personal_collections", "picture_choices", "pictures", "play_sessions", "reports", "settings",
    "sign_ins", "version_choices",
}  # fmt: skip
# What each step after 0.9.0 adds, to check it ran (the columns and tables it's named for).
STEPS = {
    2: ("table", "ebook_bookmarks"),
    3: ("columns", "accounts", {"audiobooks", "ebooks", "music", "max_rating"}),
    4: ("columns", "accounts", {"podcasts"}),
    5: ("table", "comic_series_direction"),
    6: ("table", "import_runs"),
    7: ("columns", "accounts", {"app_settings"}),
}


def _read(path: Path, sql: str, *args) -> list[tuple]:
    con = sqlite3.connect(path)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _version(path: Path) -> int:
    return _read(path, "PRAGMA user_version")[0][0]


def _tables(path: Path) -> set[str]:
    return {r[0] for r in _read(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}


def _columns(path: Path, table: str) -> set[str]:
    return {r[1] for r in _read(path, f"PRAGMA table_info({table})")}


def _before_upgrade(data: Path) -> list[Path]:
    return sorted((data / "backups").glob("bookend-*-before-upgrade.zip"))


@pytest.fixture
def old_bookend(tmp_path):
    with fake_abs_server() as abs_url:
        real = RealBookend(tmp_path, abs_url)
        con = sqlite3.connect(real.data / "bookend.db")
        con.executescript(OLD.read_text(encoding="utf-8"))
        con.close()
        yield real
        real.stop()


def test_the_fixture_is_a_090_database_and_every_step_is_checked(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript(OLD.read_text(encoding="utf-8"))
    con.close()
    assert _version(db) == 0  # 0.9.0 never numbered its databases
    assert _tables(db) == TABLES_090
    # None of what the later steps add is in it yet, so the upgrade below must make all of it.
    for step in STEPS.values():
        if step[0] == "table":
            assert step[1] not in _tables(db)
        else:
            assert not step[2] & _columns(db, step[1])
    # Step 1 (0.9.0's tables and columns) and one check for each step after it: a new step
    # needs its own line in STEPS.
    assert [m.number for m in migrations.MIGRATIONS] == [1, *STEPS] and migrations.LATEST == 7


def test_a_090_database_upgrades_when_bookend_starts(old_bookend, tmp_path):
    db = old_bookend.data / "bookend.db"
    assert _version(db) == 0 and not _before_upgrade(old_bookend.data)

    old_bookend.start()

    # Every step ran.
    assert _version(db) == migrations.LATEST
    for number, step in STEPS.items():
        if step[0] == "table":
            assert step[1] in _tables(db), number
        else:
            assert step[2] <= _columns(db, step[1]), number

    # Backed up first: one before-upgrade backup, holding the database as 0.9.0 left it.
    [backup] = _before_upgrade(old_bookend.data)
    with zipfile.ZipFile(backup) as z:
        manifest = json.loads(z.read("manifest.json"))
        inside = tmp_path / "inside.db"
        inside.write_bytes(z.read("bookend.db"))
    assert manifest["kind"] == "before-upgrade" and manifest["app"] == "Bookend"
    assert manifest["schema_version"] == 0 and manifest["upgrading_to"] == __version__
    assert manifest["version"] is None  # 0.9.0 never wrote its version into the database
    assert _version(inside) == 0 and _tables(inside) == TABLES_090
    assert "app_settings" not in _columns(inside, "accounts")
    assert _read(inside, "SELECT username FROM accounts ORDER BY id") == [("Robin",), ("kid",)]

    with httpx.Client(base_url=old_bookend.url, timeout=10) as c:
        health = c.get("/api/system/health").json()
        assert health == {"ok": True, "version": __version__}
        # Not a fresh install: kid may sign in, and Robin is still an admin.
        status = c.get("/api/auth/status").json()
        assert status == {"user": None, "first_run": False}
        robin = c.post("/api/auth/login", json=ROBIN)
        kid = c.post("/api/auth/login", json=KID)
        assert robin.status_code == 200 and kid.status_code == 200, (robin.text, kid.text)
        robin, kid = robin.json(), kid.json()

    as_robin = {"Authorization": f"Bearer {robin['token']}"}
    as_kid = {"Authorization": f"Bearer {kid['token']}"}
    with httpx.Client(base_url=old_bookend.url, timeout=10) as c:
        # What 0.9.0 kept for each person.
        me = c.get("/api/auth/status", headers=as_robin).json()["user"]
        assert me["is_admin"] and {"audiobooks", "ebooks", "comics"} <= set(me["kinds"])
        assert me["max_rating"] == "adult" and me["language"] is None
        mine = c.get("/api/me/settings", headers=as_robin).json()
        assert mine["player"]["speed"] == 1.3 and mine["reader"]["theme"] == "sepia"
        theirs = c.get("/api/auth/status", headers=as_kid).json()["user"]
        assert not theirs["is_admin"] and {"audiobooks", "ebooks"} <= set(theirs["kinds"])
        assert "comics" not in theirs["kinds"]  # 0.9.0 had comics off for kid
        assert c.get("/api/admin/users", headers=as_kid).status_code == 403

        # The Kavita key 0.9.0 saved still works, now tied to the address Bookend has.
        kavita = c.get("/api/admin/connections", headers=as_robin).json()["kavita"]
        assert kavita["saved"] and kavita["ok"] and kavita["detail"] == "Works."
    assert _read(db, "SELECT url FROM connections WHERE kind = 'kavita'") == [("http://127.0.0.1:9",)]
    assert _read(db, "SELECT page, pages FROM comic_progress") == [(4, 20)]
    assert _read(db, "SELECT count(*) FROM personal_collections") == [(1,)]
    assert _read(db, "SELECT count(*) FROM reports") == [(1,)]

    # Started again: already up to date, so no second backup.
    old_bookend.restart()
    assert _version(db) == migrations.LATEST and len(_before_upgrade(old_bookend.data)) == 1
