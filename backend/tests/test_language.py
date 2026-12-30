"""Each person's language: saved with the account, empty by default (follow
the device), kept through Settings' Reset, and never in the way of signing in."""

from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import inspect, text

from bookend import languages, migrations
from bookend.db import SessionLocal
from bookend.models import Account

from .conftest import KID, ROOT, sign_in
from .test_migrations import OLD, from_sql, version


def mine(client) -> str | None:
    return client.get("/api/auth/me").json()["user"]["language"]


def test_nobody_has_a_language_until_they_pick_one(root):
    assert mine(root) is None
    assert root.get("/api/auth/status").json()["user"]["language"] is None


def test_a_picked_language_is_on_every_device(app, root):
    r = root.put("/api/me/language", json={"language": "de"})
    assert r.status_code == 200 and r.json()["user"]["language"] == "de"
    assert mine(root) == "de"
    # Another sign-in to the same account (a phone) gets it too.
    phone = sign_in(app, ROOT)
    assert mine(phone) == "de"
    # Someone else's stays their own.
    assert mine(sign_in(app, KID)) is None


def test_codes_are_read_as_bookend_writes_them(root):
    assert root.put("/api/me/language", json={"language": "pt-br"}).json()["user"]["language"] == "pt-BR"
    assert root.put("/api/me/language", json={"language": "fr_FR"}).status_code == 422
    assert root.put("/api/me/language", json={"language": " es "}).json()["user"]["language"] == "es"


def test_an_unknown_language_is_turned_down_and_nothing_changes(root):
    root.put("/api/me/language", json={"language": "fr"})
    r = root.put("/api/me/language", json={"language": "xx"})
    assert r.status_code == 422 and r.json()["detail"] == "Bookend doesn't speak that language yet."
    assert mine(root) == "fr"


def test_empty_goes_back_to_the_devices_own(root):
    root.put("/api/me/language", json={"language": "es"})
    assert root.put("/api/me/language", json={"language": None}).json()["user"]["language"] is None
    root.put("/api/me/language", json={"language": "es"})
    assert root.put("/api/me/language", json={"language": ""}).json()["user"]["language"] is None
    with SessionLocal() as db:
        assert {a.app_settings for a in db.query(Account)} == {None}


def test_resetting_the_settings_keeps_the_language(root):
    root.put("/api/me/language", json={"language": "de"})
    root.patch("/api/me/settings", json={"reader": {"text_size": 120}})
    root.delete("/api/me/settings", params={"group": "reader"})
    root.delete("/api/me/settings")
    assert mine(root) == "de"


def test_a_damaged_or_newer_value_follows_the_device_and_signing_in_still_works(app, root):
    for stored in ('{"language": "it"}', "not json", '["de"]', '{"language": 7}'):
        with SessionLocal() as db:
            for a in db.query(Account):
                a.app_settings = stored
            db.commit()
        assert mine(root) is None, stored
        assert mine(sign_in(app, KID)) is None, stored
    # Picking one again writes a clean value.
    root.put("/api/me/language", json={"language": "fr"})
    assert mine(root) == "fr"


def test_other_settings_in_the_column_are_kept():
    a = Account(abs_user_id="x", username="x", app_settings='{"later": 1}')
    languages.set_for(a, "de")
    assert languages.of_account(a) == "de"
    languages.set_for(a, None)
    assert a.app_settings == '{"later": 1}'


def test_an_upgrade_from_database_version_5_leaves_everyones_language_empty(tmp_path):
    # A version-5 database as Bookend made it then: no import_runs and no
    # app_settings yet (dropped from a fully upgraded copy of 0.9.0's).
    eng = from_sql(tmp_path / "five.db", OLD.read_text(encoding="utf-8"))
    migrations.upgrade(eng)
    with eng.begin() as conn:
        conn.execute(text("DROP TABLE import_runs"))
        conn.execute(text("ALTER TABLE accounts DROP COLUMN app_settings"))
        conn.execute(text("PRAGMA user_version = 5"))
    assert version(eng) == 5
    seen: list[tuple[int, bool]] = []

    def backup(found: int) -> None:
        columns = {c["name"] for c in inspect(eng).get_columns("accounts")}
        seen.append((found, "app_settings" in columns))

    assert migrations.upgrade(eng, backup) == migrations.LATEST == 7
    assert seen == [(5, False)]  # the backup came first, before the new column
    with eng.connect() as conn:
        rows = conn.execute(text("SELECT username, app_settings FROM accounts ORDER BY id")).all()
        assert [tuple(r) for r in rows] == [("Robin", None), ("kid", None)]
        assert inspect(eng).has_table("import_runs")
    eng.dispose()


def test_an_upgrade_from_database_version_6_leaves_everyones_language_empty(tmp_path):
    # A version-6 database (the BookLore move-over's): import_runs, no app_settings yet.
    eng = from_sql(tmp_path / "six.db", OLD.read_text(encoding="utf-8"))
    migrations.upgrade(eng)
    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE accounts DROP COLUMN app_settings"))
        conn.execute(text("PRAGMA user_version = 6"))
    assert version(eng) == 6
    seen: list[tuple[int, bool]] = []

    def backup(found: int) -> None:
        columns = {c["name"] for c in inspect(eng).get_columns("accounts")}
        seen.append((found, "app_settings" in columns))

    assert migrations.upgrade(eng, backup) == 7
    assert seen == [(6, False)]  # the backup came first, before the new column
    with eng.connect() as conn:
        rows = conn.execute(text("SELECT username, app_settings FROM accounts ORDER BY id")).all()
        assert [tuple(r) for r in rows] == [("Robin", None), ("kid", None)]
    eng.dispose()


def test_an_upgrade_from_090_leaves_everyones_language_empty(tmp_path):
    eng = from_sql(tmp_path / "old.db", OLD.read_text(encoding="utf-8"))
    seen: list[int] = []
    assert migrations.upgrade(eng, seen.append) == 7
    assert seen == [0]
    with eng.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM accounts WHERE app_settings IS NOT NULL")).scalar() == 0
        )
    eng.dispose()


def test_the_server_keeps_every_language_the_apps_offer():
    # The website's list always, and the phone app's where its files are: it isn't in the public
    # repository yet.
    top = Path(__file__).resolve().parents[2]
    checked = []
    for app in ("frontend", "mobile"):
        path = top / app / "src" / "i18n.js"
        if app == "mobile" and not path.exists():
            continue
        names = re.search(r"export const LANGUAGE_NAMES = \{(.*?)\};", path.read_text(encoding="utf-8"), re.S)
        offered = re.findall(r"^\s*'?([A-Za-z-]+)'?:", names.group(1), re.M)
        assert sorted(offered) == sorted(languages.LANGUAGES), app
        checked.append(app)
    assert "frontend" in checked
