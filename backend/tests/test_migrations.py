"""Safe upgrades: a database made by an older Bookend opens in this one and is
brought up to date, its rows kept (bookend/migrations.py)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from bookend import migrations
from bookend.db import Base

OLD = Path(__file__).parent / "fixtures" / "bookend-0.9.0.sql"


def engine_for(path: Path):
    return create_engine(f"sqlite:///{path}", future=True)


def from_sql(path: Path, sql: str):
    con = sqlite3.connect(path)
    con.executescript(sql)
    con.close()
    return engine_for(path)


def version(eng) -> int:
    with eng.connect() as conn:
        return migrations.schema_version(conn)


def test_a_090_database_is_brought_up_to_date_with_its_rows_kept(tmp_path):
    eng = from_sql(tmp_path / "old.db", OLD.read_text(encoding="utf-8"))
    assert version(eng) == 0  # 0.9.0 never numbered its databases
    assert migrations.upgrade(eng) == migrations.LATEST
    assert version(eng) == migrations.LATEST

    # Every table and column this Bookend has.
    found = inspect(eng)
    for table in Base.metadata.sorted_tables:
        assert found.has_table(table.name), table.name
        have = {c["name"] for c in found.get_columns(table.name)}
        assert {c.name for c in table.columns} <= have, table.name

    # And what 0.9.0 kept is still there.
    with eng.connect() as conn:
        rows = conn.execute(text("SELECT username, abs_type FROM accounts ORDER BY id")).all()
        assert [tuple(r) for r in rows] == [("Robin", "root"), ("kid", "user")]
        assert conn.execute(text("SELECT page, pages FROM comic_progress")).one() == (4, 20)
        assert conn.execute(text("SELECT key FROM connections")).scalar() == "kavitaKey12345678"
        assert conn.execute(text("SELECT player FROM account_settings")).scalar() == '{"speed": 1.3}'
        assert conn.execute(text("SELECT count(*) FROM picture_choices")).scalar() == 1
    eng.dispose()


def test_upgrading_twice_changes_nothing(tmp_path):
    eng = from_sql(tmp_path / "old.db", OLD.read_text(encoding="utf-8"))
    migrations.upgrade(eng)
    with eng.connect() as conn:
        before = conn.execute(text("SELECT sql FROM sqlite_master ORDER BY name")).all()
    assert migrations.upgrade(eng) == migrations.LATEST
    with eng.connect() as conn:
        assert conn.execute(text("SELECT sql FROM sqlite_master ORDER BY name")).all() == before
    eng.dispose()


def test_every_migration_runs_on_a_database_that_already_has_it(tmp_path):
    """A migration may run again (a restore, a crash halfway): it must not fail."""
    eng = engine_for(tmp_path / "new.db")
    migrations.upgrade(eng)
    for migration in migrations.MIGRATIONS:
        with eng.begin() as conn:
            migration.apply(conn)
    eng.dispose()


def test_a_new_database_starts_at_the_latest_version(tmp_path):
    eng = engine_for(tmp_path / "new.db")
    assert migrations.upgrade(eng) == migrations.LATEST
    assert inspect(eng).has_table("accounts")
    eng.dispose()


def test_a_database_from_a_newer_bookend_is_refused(tmp_path):
    eng = engine_for(tmp_path / "newer.db")
    migrations.upgrade(eng)
    with eng.begin() as conn:
        conn.execute(text(f"PRAGMA user_version = {migrations.LATEST + 1}"))
    with pytest.raises(migrations.TooNew, match="made by a newer Bookend"):
        migrations.upgrade(eng)
    eng.dispose()


def test_migrations_are_numbered_one_after_another():
    assert [m.number for m in migrations.MIGRATIONS] == list(range(1, len(migrations.MIGRATIONS) + 1))


def test_the_backup_is_made_before_any_migration_runs(tmp_path):
    eng = from_sql(tmp_path / "old.db", OLD.read_text(encoding="utf-8"))
    seen: list[tuple[int, int]] = []

    def backup(found: int) -> None:
        seen.append((found, version(eng)))  # the database is still the old one here

    assert migrations.upgrade(eng, backup) == migrations.LATEST
    assert seen == [(0, 0)]
    # Up to date: no backup, nothing to upgrade.
    migrations.upgrade(eng, backup)
    assert seen == [(0, 0)]
    eng.dispose()


def test_a_new_database_needs_no_backup(tmp_path):
    eng = engine_for(tmp_path / "new.db")
    migrations.upgrade(eng, lambda found: pytest.fail("a new database has nothing to back up"))
    eng.dispose()


def test_when_the_backup_fails_the_database_is_left_as_it_was(tmp_path):
    eng = from_sql(tmp_path / "old.db", OLD.read_text(encoding="utf-8"))
    tables = set(inspect(eng).get_table_names())

    def broken(found: int) -> None:
        raise OSError(28, "No space left on device")

    with pytest.raises(migrations.BackupFailed) as caught:
        migrations.upgrade(eng, broken)
    assert caught.value.found == 0 and "No space left" in caught.value.reason
    assert version(eng) == 0
    assert set(inspect(eng).get_table_names()) == tables
    eng.dispose()


def test_a_newer_database_is_refused_before_any_backup(tmp_path):
    eng = engine_for(tmp_path / "newer.db")
    migrations.upgrade(eng)
    with eng.begin() as conn:
        conn.execute(text(f"PRAGMA user_version = {migrations.LATEST + 2}"))
    with pytest.raises(migrations.TooNew) as caught:
        migrations.upgrade(eng, lambda found: pytest.fail("never back up a database this Bookend can't read"))
    assert caught.value.found == migrations.LATEST + 2
    eng.dispose()
