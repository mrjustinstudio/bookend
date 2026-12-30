"""Numbered changes to Bookend's database, so every older database is brought
up to date when a newer Bookend starts (or a backup from an older one is
restored).

The database's number lives in SQLite's own ``user_version``. Bookend 0.9.0
and older never set it, so they read as 0. On start:

- A brand-new, empty database gets every table and the latest number at once.
- Otherwise each migration above the database's number runs, in order, in
  its own transaction, and the number moves up after each one.
- Before any migration runs, a backup of the database as the older Bookend
  left it is made (services/backups.before_upgrade, passed in by
  db.init_db). If that backup can't be made, nothing is changed and Bookend
  says why on every page (bookend/blocked.py).
- A database with a higher number than this Bookend knows (made by a newer
  Bookend) is refused and left untouched: Bookend won't guess at tables it
  doesn't know, and every page says so (bookend/blocked.py).

Each migration must be safe to run on a database that already has its change
(tests run them over and over). New tables and new columns that may be empty
are also added after the migrations as a safety net, but a change that needs
data moved, a default filled in or a table renamed always gets its own
numbered migration here. Never change or reorder a migration once it's
released: add a new one. tests/test_migrations.py upgrades a database made by
0.9.0 (tests/fixtures/bookend-0.9.0.sql) to the latest.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Connection, Engine, inspect, text

from .db import Base
from .words import tr

log = logging.getLogger(__name__)


class TooNew(RuntimeError):
    """The database was made by a newer Bookend."""

    def __init__(self, found: int):
        self.found = found
        super().__init__(too_new_message(found))


class BackupFailed(RuntimeError):
    """The backup made before upgrading couldn't be made, so the database
    was left as it was."""

    def __init__(self, found: int, reason: str):
        self.found = found
        self.reason = reason
        super().__init__(
            f"Bookend didn't upgrade the database (version {found} to {LATEST}): the backup made first"
            f" failed ({reason})."
        )


@dataclass(frozen=True)
class Migration:
    number: int
    name: str
    apply: Callable[[Connection], None]


def add_missing_tables_and_columns(conn: Connection) -> None:
    """Every table Bookend has, and every column that may be empty: older
    databases get what they're missing. Never removes or changes anything."""
    from . import models  # noqa: F401  (registers the tables)

    Base.metadata.create_all(conn)
    inspector = inspect(conn)
    for table in Base.metadata.sorted_tables:
        existing = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing:
                continue
            if not column.nullable:
                log.warning("schema: cannot add NOT NULL column %s.%s", table.name, column.name)
                continue
            type_str = column.type.compile(dialect=conn.dialect)
            # Reviewed: the table, column and type come from Bookend's own models, never from
            # anything typed. SQLite takes no bound values for names.
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {type_str}"))
            log.info("schema: added %s.%s (%s)", table.name, column.name, type_str)


def ebook_bookmarks(conn: Connection) -> None:
    """Bookmarks in ebooks, with notes (stage 3)."""
    from .models import EbookBookmark

    EbookBookmark.__table__.create(conn, checkfirst=True)


def title_ratings(conn: Connection) -> None:
    """Age ratings: what the sources say about each title, and ratings set
    by hand (plus each person's highest rating, an empty column)."""
    from .models import TitleRating

    TitleRating.__table__.create(conn, checkfirst=True)
    columns = {c["name"] for c in inspect(conn).get_columns("accounts")}
    for name, kind in (
        ("audiobooks", "BOOLEAN"),
        ("ebooks", "BOOLEAN"),
        ("music", "BOOLEAN"),
        ("max_rating", "VARCHAR(8)"),
    ):
        if name not in columns:
            # Reviewed: the column and type are the fixed ones listed just above.
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(f"ALTER TABLE accounts ADD COLUMN {name} {kind}"))


def podcasts(conn: Connection) -> None:
    """Podcasts: whether each person hears them, and the episode a
    listening session plays."""
    for table, name, kind in (
        ("accounts", "podcasts", "BOOLEAN"),
        ("play_sessions", "episode_id", "VARCHAR(64)"),
    ):
        columns = {c["name"] for c in inspect(conn).get_columns(table)}
        if name not in columns:
            # Reviewed: the table, column and type are the fixed ones listed just above.
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {kind}"))


def comic_series_direction(conn: Connection) -> None:
    """Page order per comic series (for manga kept with other comics)."""
    from .models import ComicSeriesDirection

    ComicSeriesDirection.__table__.create(conn, checkfirst=True)


def import_runs(conn: Connection) -> None:
    """Moving over from other apps: each move-over, for its list and Undo."""
    from .models import ImportRun

    ImportRun.__table__.create(conn, checkfirst=True)


def account_language(conn: Connection) -> None:
    """Each person's language (inside accounts.app_settings). Nobody's is set:
    everyone keeps following their device until they pick one."""
    columns = {c["name"] for c in inspect(conn).get_columns("accounts")}
    if "app_settings" not in columns:
        conn.execute(text("ALTER TABLE accounts ADD COLUMN app_settings TEXT"))


# In order. The number is the database version after the migration runs.
MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "Bookend 0.9.0's tables and columns", add_missing_tables_and_columns),
    Migration(2, "Ebook bookmarks", ebook_bookmarks),
    Migration(3, "What each person sees, and age ratings", title_ratings),
    Migration(4, "Podcasts", podcasts),
    Migration(5, "Page order per comic series", comic_series_direction),
    Migration(6, "Moving over from other apps", import_runs),
    Migration(7, "Each person's language", account_language),
)
LATEST = MIGRATIONS[-1].number


def schema_version(conn: Connection) -> int:
    return int(conn.execute(text("PRAGMA user_version")).scalar() or 0)


def _set_version(conn: Connection, number: int) -> None:
    # Reviewed: PRAGMA takes no bound values; the number is always an int from this file.
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(f"PRAGMA user_version = {int(number)}"))


def too_new_message(found: int) -> str:
    return tr(
        "This database was made by a newer Bookend (database version {found}; this Bookend knows up to"
        " {latest}). Run that Bookend again, or restore a backup made by this version.",
        found=found,
        latest=LATEST,
    )


def upgrade(engine: Engine, before_upgrade: Callable[[int], object] | None = None) -> int:
    """Bring the database up to date; its number afterwards.
    ``before_upgrade`` is called with the database's number before any
    migration runs (only when one will); if it fails, BackupFailed is raised
    and the database is left as it was."""
    from . import models  # noqa: F401  (registers the tables)

    with engine.begin() as conn:
        found = schema_version(conn)
        if found > LATEST:
            raise TooNew(found)
        if found == 0 and not inspect(conn).get_table_names():
            Base.metadata.create_all(conn)
            _set_version(conn, LATEST)
            log.info("schema: new database, version %s", LATEST)
            return LATEST
    if found < LATEST and before_upgrade is not None:
        try:
            before_upgrade(found)
        except Exception as e:  # any reason at all: never upgrade without the backup
            raise BackupFailed(found, str(e) or type(e).__name__) from e
    for migration in MIGRATIONS:
        if migration.number <= found:
            continue
        with engine.begin() as conn:
            migration.apply(conn)
            _set_version(conn, migration.number)
        log.info("schema: migration %s (%s) done", migration.number, migration.name)
    with engine.begin() as conn:
        add_missing_tables_and_columns(conn)
        return schema_version(conn)
