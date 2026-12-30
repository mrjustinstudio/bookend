"""Is Bookend working? The open health check (for Docker and Synology) and
the status page's checks.

Health is short and honest: the database answers and Audiobookshelf answers,
or it fails (503). Docker marks the container unhealthy after a few failed
checks in a row, which is what someone looking at their containers needs to
see. The answer is kept a few seconds, so a busy health checker never piles
calls onto Audiobookshelf.

The status page also checks Kavita, Bindarr and Navidrome, when they're
set up (Admin, Connections): a key that's saved but no longer works, or a
server that doesn't answer, is a failed check. Google Books shows its last
saved check (no call to Google each time the page opens), and mail whether
it's set up.
"""

from __future__ import annotations

import contextvars
import platform
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import logbuffer, migrations
from ..config import settings
from ..db import SessionLocal
from ..models import Connection
from ..words import tr
from . import backups, connections, kindle
from .abs import AbsClient, AbsError

# How long one health answer is reused, so an open address can't be used to
# keep the database busy.
HEALTH_KEEP = 15.0


def database_answers(db: Session | None = None) -> bool:
    try:
        if db is not None:
            db.execute(text("SELECT 1"))
        else:
            with SessionLocal() as own:
                own.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - any failure means "not working"
        return False
    return True


def audiobookshelf(transport: Any = None, timeout: float = 20.0) -> dict:
    """Whether Audiobookshelf answers, and its version."""
    out: dict = {"reachable": False, "version": None, "error": None}
    try:
        with AbsClient(settings.abs_url, transport=transport, timeout=timeout) as abs_:
            info = abs_.server_status()
        out.update(reachable=True, version=info["version"])
    except AbsError as e:
        out["error"] = str(e)
    return out


class Health:
    """The open health check's answer, kept HEALTH_KEEP seconds: whether
    Bookend can use its own database. Audiobookshelf and the other servers
    don't count. Restarting Bookend wouldn't bring them back, and a new
    install has none set up yet. System > Status shows them."""

    def __init__(self, keep: float = HEALTH_KEEP, clock=time.monotonic):
        self.keep = keep
        self.clock = clock
        self._lock = threading.Lock()
        self._at: float | None = None
        self._ok = False

    def ok(self) -> bool:
        with self._lock:
            now = self.clock()
            if self._at is not None and now - self._at < self.keep:
                return self._ok
            self._ok = database_answers()
            self._at = now
            return self._ok

    def forget(self) -> None:
        with self._lock:
            self._at = None


def _connection(db: Session, kind: str, transport: Any) -> dict:
    """A saved key, checked now: set_up False when there's no key (or, for
    Bindarr, no address), so nothing to check."""
    row = db.get(Connection, kind)
    url = settings.bindarr_url if kind == connections.BINDARR else settings.kavita_url
    if row is None or not url:
        return {"set_up": False, "reachable": None, "detail": tr("Not set up.")}
    try:
        detail = connections.CHECKS[kind](row.key, transport)
    except connections.KeyProblem as e:
        return {"set_up": True, "reachable": False, "detail": str(e)}
    except Exception as e:  # noqa: BLE001 - shown as a failed check, never a crash
        return {
            "set_up": True,
            "reachable": False,
            "detail": tr("Check failed: {error}", error=type(e).__name__),
        }
    return {"set_up": True, "reachable": True, "detail": detail}


def navidrome(transport: Any = None) -> dict:
    """Whether the saved Navidrome answers (a ping: no library read), with
    its own database session, as the other checks."""
    from .navidrome import Navidrome, NavidromeError  # here: navidrome needs nothing of this module

    with SessionLocal() as db:
        row = db.get(Connection, connections.NAVIDROME)
        if row is None or not row.url:
            return {"set_up": False, "reachable": None, "detail": tr("Not set up.")}
        url, username, password = row.url, row.username or "", row.key
    try:
        with Navidrome(url, username, password, transport) as nd:
            body = nd.ping()
    except (NavidromeError, ValueError) as e:
        return {"set_up": True, "reachable": False, "detail": str(e)}
    except Exception as e:  # noqa: BLE001 - shown as a failed check, never a crash
        return {
            "set_up": True,
            "reachable": False,
            "detail": tr("Check failed: {error}", error=type(e).__name__),
        }
    version = body.get("serverVersion") or ""
    return {"set_up": True, "reachable": True, "detail": f"Navidrome {version}".strip()}


def saved_services(db: Session) -> dict:
    """Google Books as its last check left it (checking costs a call to
    Google), and whether mail is set up. Never the key or the mail account."""
    row = db.get(Connection, connections.GOOGLE_BOOKS)
    google = {
        "set_up": row is not None,
        "ok": bool(row and row.ok),
        "checked_at": row.checked_at if row else None,
        "detail": row.detail if row else tr("Not set up."),
    }
    return {"google_books": google, "mail": {"set_up": kindle.mail_ready(kindle.get_settings(db))}}


def checks(
    db: Session,
    *,
    abs_transport: Any,
    kavita_transport: Any,
    bindarr_transport: Any,
    navidrome_transport: Any = None,
) -> dict:
    """Audiobookshelf, Kavita, Bindarr and Navidrome, checked side by side,
    Google Books and mail as saved, and whether everything that's set up
    works."""
    with ThreadPoolExecutor(max_workers=4) as pool:

        def submit(fn, *args):
            # In this request's language (bookend/words.py): pool threads don't carry it.
            return pool.submit(contextvars.copy_context().run, fn, *args)

        abs_ = submit(audiobookshelf, abs_transport)
        # Each check gets its own database session: sessions aren't shared between threads.
        kavita = submit(_checked_with_own_session, connections.KAVITA, kavita_transport)
        bindarr = submit(_checked_with_own_session, connections.BINDARR, bindarr_transport)
        music = submit(navidrome, navidrome_transport)
        out = {
            "database": {"reachable": database_answers(db)},
            "audiobookshelf": abs_.result(),
            "kavita": kavita.result(),
            "bindarr": bindarr.result(),
            "navidrome": music.result(),
            **saved_services(db),
        }
    servers = (out["kavita"], out["bindarr"], out["navidrome"])
    google = out["google_books"]
    out["ok"] = (
        out["database"]["reachable"]
        and out["audiobookshelf"]["reachable"]
        and all(c["reachable"] for c in servers if c["set_up"])
        and (google["ok"] or not google["set_up"])
    )
    return out


def database_facts(db: Session) -> dict:
    """The database file's size (with its write-ahead log) and version."""
    size = 0
    for suffix in ("", "-wal"):
        path = settings.db_path.with_name(settings.db_path.name + suffix)
        if path.is_file():
            size += path.stat().st_size
    return {"size": size, "schema_version": migrations.schema_version(db.connection())}


def server_facts() -> dict:
    """For System > Status: what Bookend runs on, where it keeps its data and
    logs, and the room left on the data folder's disk (DESIGN-RULES B4.1)."""
    folder = settings.data_dir.resolve()
    try:
        disk = shutil.disk_usage(folder)
        room = {"free": disk.free, "total": disk.total}
    except OSError:
        room = None
    logs = logbuffer.log_dir()
    return {
        "runtime": tr(
            "Python {version} on {system}", version=platform.python_version(), system=platform.system()
        )
        if platform.system()
        else tr("Python {version} on an unknown system", version=platform.python_version()),
        "data_folder": str(folder),
        "log_folder": str(logs) if logs else None,
        "disk": room,
    }


def backup_facts(db: Session) -> dict:
    """The newest backup, how many there are, and the daily backup's settings."""
    found = backups.list_all()
    return {"last": found[0] if found else None, "count": len(found), **backups.get_settings(db)}


def _checked_with_own_session(kind: str, transport: Any) -> dict:
    with SessionLocal() as db:
        return _connection(db, kind, transport)
