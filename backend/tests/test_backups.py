"""Settings > Backups: backing up, downloading, deleting, the daily backup,
and restoring (services/backups.py, api/backups.py)."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile

from sqlalchemy import text

from bookend import __version__, migrations
from bookend.db import VERSION_KEY, SessionLocal, engine, init_db
from bookend.models import Report
from bookend.services import backups

DAY = 24 * 3600
T = 1798761600  # 2027-01-01, midnight UTC


def reports() -> list[str]:
    with SessionLocal() as db:
        return [r.note for r in db.query(Report).order_by(Report.id)]


def add_report(note: str) -> None:
    with SessionLocal() as db:
        db.add(Report(account_id=1, item_id="item-1", title="A Book", kind="other", note=note))
        db.commit()


def test_an_admin_backs_up_and_sees_the_backup(root):
    add_report("Kept in the backup")
    r = root.post("/api/admin/backups")
    assert r.status_code == 200, r.text
    made = r.json()["made"]
    assert made["kind"] == "manual" and made["version"] == __version__
    assert made["schema_version"] == migrations.LATEST and made["size"] > 0
    listing = root.get("/api/admin/backups").json()
    assert [b["name"] for b in listing["backups"]] == [made["name"]]
    assert listing["settings"] == {"daily": True, "keep": 7}
    assert "keep it private" in listing["warning"]

    # The file: a manifest and a copy of the database, nothing else.
    r = root.get(f"/api/admin/backups/{made['name']}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert f'filename="{made["name"]}"' in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert sorted(z.namelist()) == ["bookend.db", "manifest.json"]
        manifest = json.loads(z.read("manifest.json"))
        db_bytes = z.read("bookend.db")
    assert manifest["app"] == "Bookend" and manifest["kind"] == "manual"
    assert "keep it private" in manifest["warning"]
    copy = backups.folder() / "copy.db"
    copy.write_bytes(db_bytes)
    con = sqlite3.connect(copy)
    assert con.execute("SELECT note FROM reports").fetchall() == [("Kept in the backup",)]
    con.close()
    copy.unlink()


def test_backups_are_for_admins_only(root, kid):
    name = root.post("/api/admin/backups").json()["made"]["name"]
    assert kid.get("/api/admin/backups").status_code == 403
    assert kid.post("/api/admin/backups").status_code == 403
    assert kid.get(f"/api/admin/backups/{name}").status_code == 403
    assert kid.delete(f"/api/admin/backups/{name}").status_code == 403
    assert kid.post(f"/api/admin/backups/{name}/restore", json={"confirm": "restore"}).status_code == 403
    assert kid.post("/api/admin/backups-upload/restore?confirm=restore", content=b"x").status_code == 403


def test_only_backup_names_are_served_or_deleted(root):
    for bad in ("bookend.db", "..%2Fbookend.db", "bookend-2027-01-01-000000-manual.zip.part", "nothing.zip"):
        assert root.get(f"/api/admin/backups/{bad}").status_code == 404, bad
        assert root.delete(f"/api/admin/backups/{bad}").status_code in (404, 405), bad


def test_deleting_a_backup(root):
    name = root.post("/api/admin/backups").json()["made"]["name"]
    r = root.delete(f"/api/admin/backups/{name}")
    assert r.status_code == 200 and r.json()["backups"] == []
    assert root.delete(f"/api/admin/backups/{name}").status_code == 404


def test_the_daily_backup_keeps_the_newest_few(root):
    r = root.put("/api/admin/backups/settings", json={"daily": True, "keep": 3})
    assert r.json()["settings"] == {"daily": True, "keep": 3}
    assert root.put("/api/admin/backups/settings", json={"daily": True, "keep": 0}).status_code == 422
    by_hand = backups.make("manual", T - DAY)
    with SessionLocal() as db:
        for day in range(5):
            assert backups.run_daily(db, T + day * DAY) is not None
            # Once a day: an hour later there's nothing to do.
            assert backups.run_daily(db, T + day * DAY + 3600) is None
    kinds = [(b["kind"], b["created"][:10]) for b in backups.list_all()]
    assert kinds == [
        ("daily", "2027-01-05"),
        ("daily", "2027-01-04"),
        ("daily", "2027-01-03"),
        ("manual", "2026-12-31"),  # backups made by hand stay
    ]
    assert by_hand["name"] in {b["name"] for b in backups.list_all()}


def test_no_daily_backup_when_it_is_off(root):
    root.put("/api/admin/backups/settings", json={"daily": False, "keep": 7})
    with SessionLocal() as db:
        assert backups.run_daily(db, T) is None
    assert backups.list_all() == []


def test_the_chores_make_the_daily_backup(app):
    assert app.state.chores.run_due(T) == {"backup": backups.list_all()[0]["name"], "update_check": True}
    assert app.state.chores.run_due(T + 60) == {}


def test_restoring_a_listed_backup_puts_it_back_after_a_fresh_backup(root):
    add_report("Before")
    name = root.post("/api/admin/backups").json()["made"]["name"]
    add_report("After")
    assert reports() == ["Before", "After"]
    # Restoring needs the admin's yes.
    assert root.post(f"/api/admin/backups/{name}/restore", json={}).status_code == 422
    r = root.post(f"/api/admin/backups/{name}/restore", json={"confirm": "restore"})
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["restored"]["version"] == __version__ and done["schema_version"] == migrations.LATEST
    assert done["before"]["kind"] == "before-restore"
    assert reports() == ["Before"]
    # The fresh backup has what was there just before.
    assert (
        root.post(
            f"/api/admin/backups/{done['before']['name']}/restore", json={"confirm": "restore"}
        ).status_code
        == 200
    )
    assert reports() == ["Before", "After"]
    # Still signed in, and Bookend still works.
    assert root.get("/api/auth/status").json()["user"]["username"] == "Robin"


def test_restoring_an_uploaded_backup(root):
    add_report("In the file")
    name = root.post("/api/admin/backups").json()["made"]["name"]
    data = root.get(f"/api/admin/backups/{name}").content
    root.delete(f"/api/admin/backups/{name}")
    add_report("Made later")
    url = "/api/admin/backups-upload/restore"
    assert root.post(url, content=data).status_code == 422  # no yes
    r = root.post(f"{url}?confirm=restore", content=data, headers={"content-type": "application/zip"})
    assert r.status_code == 200, r.text
    assert reports() == ["In the file"]
    assert [b["kind"] for b in backups.list_all()] == ["before-restore"]


def zipped(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


def test_files_that_are_not_bookend_backups_are_refused(root):
    url = "/api/admin/backups-upload/restore?confirm=restore"
    manifest = json.dumps({"app": "Bookend", "version": "9.9.9"}).encode()
    cases = {
        b"": "Choose a backup file first.",
        b"not a zip at all": "it isn't a zip file",
        zipped({"manifest.json": manifest}): "no database in it",
        zipped({"manifest.json": b'{"app": "Other"}', "bookend.db": b""}): "isn't a Bookend backup",
        zipped({"manifest.json": manifest, "bookend.db": b"garbage" * 100}): "can't be opened",
    }
    for content, words in cases.items():
        r = root.post(url, content=content)
        assert r.status_code == 422, (words, r.text)
        assert words in r.json()["detail"]

    # A backup from a newer Bookend.
    name = root.post("/api/admin/backups").json()["made"]["name"]
    with zipfile.ZipFile(io.BytesIO(root.get(f"/api/admin/backups/{name}").content)) as z:
        db_bytes = z.read("bookend.db")
    newer = backups.folder() / "newer.db"
    newer.write_bytes(db_bytes)
    con = sqlite3.connect(newer)
    con.execute(f"PRAGMA user_version = {migrations.LATEST + 1}")
    con.commit()
    con.close()
    r = root.post(url, content=zipped({"manifest.json": manifest, "bookend.db": newer.read_bytes()}))
    newer.unlink()
    assert r.status_code == 422 and "made by a newer Bookend" in r.json()["detail"]
    # Nothing was restored, and no before-restore backup was made.
    assert [b["kind"] for b in backups.list_all()] == ["manual"]


def database_version() -> int:
    with engine.connect() as conn:
        return int(conn.execute(text("PRAGMA user_version")).scalar())


def test_a_backup_named_for_the_old_version_is_made_before_an_upgrade(root):
    add_report("Made by the older Bookend")
    with engine.begin() as conn:
        conn.execute(text(f"PRAGMA user_version = {migrations.LATEST - 1}"))
        conn.execute(text("UPDATE settings SET value = '0.9.5' WHERE key = :key"), {"key": VERSION_KEY})
    assert init_db() == migrations.LATEST
    [made] = backups.list_all()
    assert made["kind"] == "before-upgrade" and made["version"] == "0.9.5"
    assert made["schema_version"] == migrations.LATEST - 1 and made["upgrading_to"] == __version__
    with SessionLocal() as db:
        from bookend.models import Setting

        assert db.get(Setting, VERSION_KEY).value == __version__
    # Up to date now: starting again makes no more.
    init_db()
    assert [b["name"] for b in backups.list_all()] == [made["name"]]
    # The admin sees it in the list, and it can be put back. Restoring
    # upgrades it again, without another before-upgrade backup.
    listed = root.get("/api/admin/backups").json()["backups"]
    assert [(b["kind"], b["upgrading_to"]) for b in listed] == [("before-upgrade", __version__)]
    add_report("Made after the upgrade")
    r = root.post(f"/api/admin/backups/{made['name']}/restore", json={"confirm": "restore"})
    assert r.status_code == 200, r.text
    assert r.json()["schema_version"] == migrations.LATEST == database_version()
    assert reports() == ["Made by the older Bookend"]
    assert sorted(b["kind"] for b in backups.list_all()) == ["before-restore", "before-upgrade"]


def test_the_last_before_upgrade_backup_skips_ones_from_newer_bookends(root):
    assert backups.last_before_upgrade() is None
    made = backups.make("before-upgrade", T)
    assert backups.last_before_upgrade()["name"] == made["name"]
    backups.make("manual", T + 60)
    assert backups.last_before_upgrade()["name"] == made["name"]


def test_a_backup_with_dot_names_or_a_link_writes_nothing_outside(tmp_path):
    # Restoring reads two fixed entries (manifest.json and bookend.db) into a file Bookend names
    # itself; it never unpacks a backup by the names inside it. An entry named "../escape.db",
    # one named "..", and a bookend.db that is a link to another file change nothing outside
    # and are turned down.
    import stat

    bad = tmp_path / "upload" / "bad.zip"
    bad.parent.mkdir()
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("manifest.json", json.dumps({"app": "Bookend"}))
        z.writestr("../escape.db", b"SQLite format 3\x00")
        z.writestr("..", b"x")
        link = zipfile.ZipInfo("bookend.db")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(link, "/etc/passwd")
    into = tmp_path / "upload" / "work" / "check.db"
    into.parent.mkdir()
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    try:
        backups.check_file(bad, into)
    except backups.BadBackup as e:
        assert "can't be opened" in str(e) or "isn't Bookend's" in str(e)
    else:
        raise AssertionError("a link in place of the database was taken")
    after = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    assert [p for p in after if p not in before] == [into.relative_to(tmp_path)]
    assert not (tmp_path / "escape.db").exists() and into.read_bytes() == b"/etc/passwd"
