"""Backups of Bookend's database, and restoring one (Admin > Backups).

A backup is one zip file in <data folder>/backups holding ``bookend.db`` (a
consistent copy, taken with SQLite's own backup while Bookend runs) and
``manifest.json`` (which Bookend made it, its database version, when and
why). The database holds every person's account and settings, sign-ins,
collections, reports, comic places, matching history and Bookend's own
settings, and also the saved Audiobookshelf, Kavita and Bindarr keys: a
backup must be kept private. Books, audio, comics and the pictures people
put up are never in a backup (they're media; back up the data folder for the
pictures).

Restoring always makes a fresh backup first, then copies the backup's
database over the live one and brings it up to date (bookend/migrations.py).
A backup from a newer Bookend is refused.

Before a newer Bookend upgrades the database, it always makes a
"before-upgrade" backup: the database as the older Bookend left it, named in
its manifest for that older version (before_upgrade, called by
migrations.upgrade through db.init_db).
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import tempfile
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from .. import __version__
from ..config import settings
from ..db import VERSION_KEY, engine, init_db
from ..migrations import LATEST, too_new_message
from ..models import Setting
from ..words import keep, tr

log = logging.getLogger(__name__)

KINDS = ("manual", "daily", "before-restore", "before-upgrade", "before-import")
NAME = re.compile(
    r"^bookend-(\d{4}-\d{2}-\d{2}-\d{6})-(manual|daily|before-restore|before-upgrade|before-import)\.zip$"
)
# Backups made before a move-over from another app: the newest few stay.
KEEP_BEFORE_IMPORT = 5
# One backup covers move-overs made close together.
IMPORT_BACKUP_SECONDS = 10 * 60
DB_NAME, MANIFEST = "bookend.db", "manifest.json"
WARNING = keep("Contains your keys and everyone's sign-ins: keep it private.")

# Bookend's own settings for backups (the settings table).
DAILY, KEEP = "backups.daily", "backups.keep"
KEEP_DEFAULT, KEEP_MOST = 7, 30
DAY = 24 * 3600

# An uploaded backup may be this big, and its database this big unpacked.
MAX_UPLOAD = 512 * 1024 * 1024
MAX_DATABASE = 2 * 1024 * 1024 * 1024


class BadBackup(Exception):
    """A file that can't be restored, with the reason in plain words."""


def folder() -> Path:
    d = settings.data_dir / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def path_for(name: str) -> Path | None:
    """A backup's file, by name; None for anything that isn't one."""
    if not NAME.match(name):
        return None
    p = folder() / name
    return p if p.is_file() else None


# --- settings --------------------------------------------------------------------


def _setting(db: Session, key: str, default: str) -> str:
    row = db.get(Setting, key)
    return row.value if row is not None else default


def get_settings(db: Session) -> dict:
    try:
        keep = int(_setting(db, KEEP, str(KEEP_DEFAULT)))
    except ValueError:
        keep = KEEP_DEFAULT
    return {"daily": _setting(db, DAILY, "1") == "1", "keep": max(1, min(KEEP_MOST, keep))}


def save_settings(db: Session, daily: bool, keep: int) -> dict:
    db.merge(Setting(key=DAILY, value="1" if daily else "0"))
    db.merge(Setting(key=KEEP, value=str(max(1, min(KEEP_MOST, keep)))))
    db.commit()
    return get_settings(db)


# --- making and listing ------------------------------------------------------------


def _copy_database(to: Path) -> int:
    """A consistent copy of the live database (SQLite's online backup); its
    database version."""
    src = sqlite3.connect(settings.db_path)
    dst = sqlite3.connect(to)
    try:
        with dst:
            src.backup(dst)
        return int(dst.execute("PRAGMA user_version").fetchone()[0])
    finally:
        dst.close()
        src.close()


def _version_in(path: Path) -> str | None:
    """The Bookend that last opened the database at ``path`` (db.VERSION_KEY);
    None when it never said (Bookend 0.9.0 and older)."""
    try:
        con = sqlite3.connect(path)
        try:
            row = con.execute("SELECT value FROM settings WHERE key = ?", (VERSION_KEY,)).fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return row[0] if row and row[0] else None


def make(kind: str = "manual", now: float | None = None) -> dict:
    """A new backup; what the list shows for it. A before-upgrade backup is
    named for the Bookend that made the data, not this one."""
    if kind not in KINDS:
        raise ValueError(kind)
    when = datetime.fromtimestamp(now if now is not None else time.time(), UTC)
    name = f"bookend-{when:%Y-%m-%d-%H%M%S}-{kind}.zip"
    target = folder() / name
    with tempfile.TemporaryDirectory(dir=folder()) as tmp:
        copy = Path(tmp) / DB_NAME
        schema = _copy_database(copy)
        manifest = {
            "app": "Bookend",
            "version": _version_in(copy) if kind == "before-upgrade" else __version__,
            "schema_version": schema,
            "created": when.isoformat(timespec="seconds"),
            "kind": kind,
            "warning": WARNING,
        }
        if kind == "before-upgrade":
            manifest["upgrading_to"] = __version__
        part = target.with_suffix(".part")
        with zipfile.ZipFile(part, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFEST, json.dumps(manifest, indent=2))
            z.write(copy, DB_NAME)
        part.replace(target)
    log.info("Backup made: %s (%s bytes)", name, target.stat().st_size)
    return describe(target)


def describe(path: Path) -> dict:
    """What the list shows for one backup file."""
    m = NAME.match(path.name)
    stat = path.stat()
    info = {
        "name": path.name,
        "size": stat.st_size,
        "kind": m.group(2) if m else None,
        "created": None,
        "version": None,
        "schema_version": None,
        "upgrading_to": None,
    }
    try:
        with zipfile.ZipFile(path) as z:
            manifest = json.loads(z.read(MANIFEST))
        info.update(
            created=manifest.get("created"),
            version=manifest.get("version"),
            schema_version=manifest.get("schema_version"),
            upgrading_to=manifest.get("upgrading_to"),
        )
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        pass
    if info["created"] is None and m:
        info["created"] = datetime.strptime(m.group(1), "%Y-%m-%d-%H%M%S").replace(tzinfo=UTC).isoformat()
    return info


def list_all() -> list[dict]:
    """Every backup, newest first."""
    found = [describe(p) for p in folder().iterdir() if p.is_file() and NAME.match(p.name)]
    return sorted(found, key=lambda b: b["name"][len("bookend-") : len("bookend-") + 17], reverse=True)


def delete(name: str) -> bool:
    p = path_for(name)
    if p is None:
        return False
    p.unlink()
    log.info("Backup deleted: %s", name)
    return True


def prune(keep: int) -> list[str]:
    """Drop the oldest daily backups beyond ``keep``. Backups made by hand
    and before a restore stay until someone deletes them."""
    daily = [b["name"] for b in list_all() if b["kind"] == "daily"]
    gone = daily[keep:]
    for name in gone:
        delete(name)
    return gone


def before_upgrade(schema: int) -> dict:
    """The backup made before the database (now at version ``schema``) is
    upgraded: always, and the upgrade waits for it (migrations.upgrade)."""
    made = make("before-upgrade")
    log.info("Backup made before upgrading the database from version %s: %s", schema, made["name"])
    return made


def _made_at(backup: dict) -> float:
    try:
        return datetime.fromisoformat(backup["created"]).timestamp()
    except (TypeError, ValueError):
        return 0.0


def before_import(now: float | None = None) -> dict:
    """The backup made before a move-over saves anything (MOVING-OVER.md):
    a new one unless one was made in the last few minutes; the oldest beyond
    KEEP_BEFORE_IMPORT go."""
    now = now if now is not None else time.time()
    made = [b for b in list_all() if b["kind"] == "before-import"]
    if made and now - _made_at(made[0]) < IMPORT_BACKUP_SECONDS:
        return made[0]
    backup = make("before-import", now)
    for old in [b["name"] for b in list_all() if b["kind"] == "before-import"][KEEP_BEFORE_IMPORT:]:
        delete(old)
    return backup


def last_before_upgrade() -> dict | None:
    """The newest before-upgrade backup this Bookend can restore (its
    database isn't from a newer Bookend), for the "newer database" page."""
    for b in list_all():
        if (
            b["kind"] == "before-upgrade"
            and b["schema_version"] is not None
            and b["schema_version"] <= LATEST
        ):
            return b
    return None


def last_daily_at() -> float | None:
    for b in list_all():
        if b["kind"] == "daily" and b["created"]:
            return datetime.fromisoformat(b["created"]).timestamp()
    return None


def run_daily(db: Session, now: float | None = None) -> dict | None:
    """The daily backup, when it's on and a day has passed; the new backup or None."""
    now = now if now is not None else time.time()
    chosen = get_settings(db)
    if not chosen["daily"]:
        return None
    last = last_daily_at()
    if last is not None and now - last < DAY - 600:  # a little slack for the hourly check
        return None
    made = make("daily", now)
    prune(chosen["keep"])
    return made


# --- restoring ---------------------------------------------------------------------


def check_file(path: Path, into: Path) -> dict:
    """Unpack a backup's database into ``into`` and check it can be restored;
    its manifest. BadBackup says why not."""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if MANIFEST not in names or DB_NAME not in names:
                raise BadBackup(tr("That isn't a Bookend backup: it has no database in it."))
            manifest = json.loads(z.read(MANIFEST))
            if manifest.get("app") != "Bookend":
                raise BadBackup(tr("That isn't a Bookend backup."))
            if z.getinfo(DB_NAME).file_size > MAX_DATABASE:
                raise BadBackup(tr("That backup's database is too big to be Bookend's."))
            with z.open(DB_NAME) as src, open(into, "wb") as dst:
                while chunk := src.read(1024 * 1024):
                    dst.write(chunk)
    except zipfile.BadZipFile:
        raise BadBackup(tr("That isn't a Bookend backup (it isn't a zip file).")) from None
    except (KeyError, ValueError):
        raise BadBackup(tr("That backup's description can't be read.")) from None
    try:
        con = sqlite3.connect(into)
        try:
            if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BadBackup(tr("That backup's database is damaged."))
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            schema = int(con.execute("PRAGMA user_version").fetchone()[0])
        finally:
            con.close()
    except sqlite3.DatabaseError:
        raise BadBackup(tr("That backup's database can't be opened.")) from None
    if "accounts" not in tables:
        raise BadBackup(tr("That backup's database isn't Bookend's."))
    if schema > LATEST:
        raise BadBackup(too_new_message(schema))
    return manifest


def restore(path: Path) -> dict:
    """Make a fresh backup, then put the backup at ``path`` in place of the
    live database and bring it up to date."""
    with tempfile.TemporaryDirectory(dir=folder()) as tmp:
        unpacked = Path(tmp) / DB_NAME
        manifest = check_file(path, unpacked)
        before = make("before-restore")
        engine.dispose()  # no pooled connection holds the old database open
        src = sqlite3.connect(unpacked)
        dst = sqlite3.connect(settings.db_path, timeout=30)
        try:
            with dst:
                src.backup(dst)
        finally:
            dst.close()
            src.close()
        engine.dispose()
    schema = init_db(backup_first=False)  # the backup made above already holds what was live
    log.warning("Restored the backup made %s (Bookend %s)", manifest.get("created"), manifest.get("version"))
    return {
        "restored": {"created": manifest.get("created"), "version": manifest.get("version")},
        "before": before,
        "schema_version": schema,
    }
