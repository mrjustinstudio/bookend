"""The "Copy diagnostics" report (STUDIO-GAPS.md, gap 7): plain text an admin
can paste into a problem report. It says how this server is doing and leaves
out names, addresses, keys and file paths. Copied from The Vault's.

Two layers keep those out. The report's own lines only ever hold counts,
versions, times, sizes and yes/no. Every bit of text that came from outside
(a check's detail, a log line) goes through ``scrub``: the values this server
knows are private (people's names and Kindle addresses, the mail account,
connection addresses and keys, the data folder) are replaced first, then
anything that looks like an email, a web or network address, a file path or
a key.

The report is in English whatever the admin's language: it's for whoever
reads the problem report.
"""

from __future__ import annotations

import platform
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__, logbuffer, migrations
from ..config import settings
from ..models import (
    Account,
    ComicProgress,
    Connection,
    EbookBookmark,
    ImportRun,
    PersonalCollection,
    Picture,
    Report,
    Setting,
    SignIn,
)
from . import backups, kindle, updates
from . import status as status_

RECENT_PROBLEMS = 20
LINE_MAX = 300
# Text is cut to this many letters before the patterns below run. Some take time
# that grows with the square of a line's length on odd text (a.a.a.…), and only
# LINE_MAX letters are kept in the end.
SCRUB_MAX = 2000

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LINK = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://\S+")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b")
# IPv6: one with "::", or with at least five colons (so a time like 12:34:56 stays).
_IPV6 = re.compile(r"(?i)(?<![\w:])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![\w:])")
# Folders before the last may have spaces in them ("/volume1/Audio Books/x.m4b").
_WIN_PATH = re.compile(
    r"(?i)(?<![\w])(?:[a-z]:[\\/]|\\\\)(?:[^\s'\"<>|\\/]+(?: [^\s'\"<>|\\/]+)*[\\/])*[^\s'\"<>|]*"
)
_POSIX_PATH = re.compile(r"(?<![\w.~])~?/(?:[\w.@+-]+(?: [\w.@+-]+)*/)+[\w.@+-]*")
# Host names: ones ending in a well-known or home-network ending, or with at
# least three parts that don't end like a file name.
_TLDS = (
    "com|net|org|io|me|app|dev|info|biz|us|uk|de|ca|eu|xyz|cloud|site|online|tv|studio|"
    "local|lan|home|internal|arpa|localdomain|corp|box"
)
_FILE_ENDINGS = {
    "db", "log", "json", "py", "jpg", "jpeg", "png", "gif", "webp", "zip", "gz", "txt", "csv",
    "epub", "pdf", "cbz", "cbr", "m4b", "mp3", "m4a", "flac", "opus", "ogg",
    "xml", "html", "js", "css", "bak", "tmp", "sqlite", "wal", "shm", "dll", "exe",
}  # fmt: skip
_HOST_TLD = re.compile(r"(?i)\b(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:" + _TLDS + r")\b(?::\d{1,5})?")
_HOST_LONG = re.compile(r"(?i)\b(?:[a-z0-9-]+\.){2,}([a-z]{2,24})\b")
# Long runs of letters, digits, dashes and underscores: keys, tokens, ids.
_TOKEN = re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{24,}\b")
# A JSON web token (Audiobookshelf's keys are these).
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*")


def _host(url: str | None) -> list[str]:
    host = re.sub(r"(?i)^[a-z][a-z0-9+.-]*://", "", url or "").split("/")[0].split("@")[-1]
    return [host, host.rsplit(":", 1)[0]] if host else []


def private_values(db: Session) -> list[str]:
    """What this server knows is private, longest first."""
    values: set[str] = set()
    for row in db.execute(select(Account.username, Account.kindle_email)):
        values.update(v for v in row if v)
    for row in db.scalars(select(Connection)):
        values.update((row.key, row.url, row.username, row.saved_by))
        values.update(_host(row.url))
    for url in (settings.abs_url, settings.kavita_url, settings.bindarr_url):
        values.add(url)
        values.update(_host(url))
    booklore = db.get(Setting, "move_over.booklore_address")
    if booklore is not None:
        values.add(booklore.value)
        values.update(_host(booklore.value))
    mail = kindle.get_settings(db)
    for name in ("smtp_host", "smtp_username", "smtp_password", "smtp_from", "smtp_from_name"):
        values.add(str(mail.get(name) or ""))
    for folder in (settings.data_dir, settings.db_path, logbuffer.log_dir()):
        if folder:
            values.add(str(folder))
            values.add(str(Path(folder).resolve()))
    values.add(settings.url_base or "")
    return sorted((v.strip() for v in values if v and len(str(v).strip()) >= 2), key=len, reverse=True)


def _cut(text: str, limit: int = SCRUB_MAX) -> str:
    """The first ``limit`` letters of ``text`` (single spaces only), less the
    word the cut goes through: half a key or address might not look like one
    to the patterns."""
    if len(text) <= limit:
        return text
    if text[limit] == " ":
        return text[:limit]
    return text[:limit].rpartition(" ")[0]


def scrub(text: Any, private: list[str]) -> str:
    """``text`` with names, addresses, keys and file paths taken out."""
    if not text:
        return ""
    text = logbuffer.redact(_cut(" ".join(str(text).split())))
    for value in private:
        text = re.sub(r"(?i)(?<!\w)" + re.escape(value) + r"(?!\w)", "[private]", text)
    text = _LINK.sub("[link]", text)
    text = _EMAIL.sub("[email]", text)
    text = _WIN_PATH.sub("[path]", text)
    text = _POSIX_PATH.sub("[path]", text)
    text = _IPV4.sub("[address]", text)
    text = _IPV6.sub(
        lambda m: "[address]" if "::" in m.group(0) or m.group(0).count(":") >= 5 else m.group(0), text
    )
    text = _HOST_TLD.sub("[address]", text)
    text = _HOST_LONG.sub(lambda m: m.group(0) if m.group(1).lower() in _FILE_ENDINGS else "[address]", text)
    text = _JWT.sub("[key]", text)
    text = _TOKEN.sub("[key]", text)
    return text[:LINE_MAX]


def _size(n: int | None) -> str:
    n = n or 0
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _many(n: int, one: str, more: str | None = None) -> str:
    return f"{n} {one if n == 1 else more or one + 's'}"


def _when(value: Any) -> str:
    """An ISO time, or seconds (or ms) since 1970, as a UTC minute."""
    if not value:
        return "never"
    try:
        if isinstance(value, int | float):
            stamp = datetime.fromtimestamp(value / 1000 if value > 1e11 else value, UTC)
        else:
            stamp = datetime.fromisoformat(str(value))
    except (ValueError, OverflowError, OSError):
        return "unknown"
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _counts(db: Session) -> dict[str, int]:
    def count(model: Any, *where: Any) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    return {
        "people": count(Account),
        "admins": count(Account, Account.abs_type.in_(("root", "admin"))),
        "sign_ins": count(SignIn),
        "collections": count(PersonalCollection),
        "comic_places": count(ComicProgress),
        "ebook_bookmarks": count(EbookBookmark),
        "pictures": count(Picture),
        "open_problems": count(Report, Report.status == "open"),
        "move_overs": count(ImportRun),
    }


def _check_line(name: str, c: dict, private: list[str]) -> str:
    if not c.get("set_up", True):
        return f"  Not set up: {name}"
    ok = c.get("reachable") if "reachable" in c else c.get("ok")
    detail = scrub(c.get("detail") or c.get("error") or c.get("version"), private)
    return f"  {'OK' if ok else 'Problem'}: {name}" + (f": {detail}" if detail else "")


def report(db: Session, *, transports: dict[str, Any] | None = None) -> str:
    private = private_values(db)
    t = transports or {}
    found = status_.checks(
        db,
        abs_transport=t.get("abs"),
        kavita_transport=t.get("kavita"),
        bindarr_transport=t.get("bindarr"),
        navidrome_transport=t.get("navidrome"),
    )
    facts = status_.database_facts(db)
    server = status_.server_facts()
    disk = server.get("disk")
    up = updates.summary(db)
    found_backups = backups.list_all()
    backup_settings = backups.get_settings(db)
    c = _counts(db)
    google = found["google_books"]
    lines = [
        f"Bookend diagnostics, made {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
        "Names, addresses, keys and file paths are left out.",
        "",
        f"Version: {__version__} (database schema {facts['schema_version']}, newest known "
        f"{migrations.LATEST})",
        f"Runtime: Python {platform.python_version()} on {platform.system() or 'an unknown system'}",
        f"Served under a sub-path: {'yes' if settings.url_base else 'no'}",
        "Checking for new versions: "
        + (
            f"on, newest {scrub(up.get('latest'), private) or 'not known yet'}, last check "
            f"{_when(up.get('checked_at'))}"
            if up["enabled"]
            else "off"
        ),
        f"Sizes: database {_size(facts['size'])}, backups "
        f"{_size(sum(b.get('size') or 0 for b in found_backups))}"
        + (f"; disk {_size(disk['free'])} free of {_size(disk['total'])}" if disk else "; disk size unknown"),
        "Counts: "
        + ", ".join(
            (
                f"{_many(c['people'], 'person', 'people')} ({_many(c['admins'], 'admin')})",
                _many(c["sign_ins"], "signed-in device"),
                _many(c["collections"], "personal collection"),
                _many(c["comic_places"], "comic place"),
                _many(c["ebook_bookmarks"], "ebook bookmark"),
                _many(c["pictures"], "picture"),
                _many(c["open_problems"], "open problem"),
                _many(c["move_overs"], "move-over"),
            )
        ),
        f"Daily backups: {'on' if backup_settings['daily'] else 'off'}, keeping "
        f"{backup_settings['keep']}; {_many(len(found_backups), 'backup')}, newest "
        f"{_when(found_backups[0].get('created')) if found_backups else 'none'}",
        "",
        "Checks:",
        f"  {'OK' if found['database']['reachable'] else 'Problem'}: Database",
        _check_line(
            "Audiobookshelf",
            {
                **found["audiobookshelf"],
                "detail": found["audiobookshelf"]["error"]
                or (
                    f"version {found['audiobookshelf']['version']}"
                    if found["audiobookshelf"]["version"]
                    else ""
                ),
            },
            private,
        ),
        _check_line("Kavita", found["kavita"], private),
        _check_line("Bindarr", found["bindarr"], private),
        _check_line("Navidrome", found["navidrome"], private),
        _check_line("Google Books", {**google, "reachable": google["ok"]}, private),
        f"  {'OK' if found['mail']['set_up'] else 'Not set up'}: Mail for Send to Kindle",
    ]
    problems = logbuffer.buffer.query(level="WARNING", limit=RECENT_PROBLEMS)
    lines += ["", f"Recent warnings and errors (newest first, up to {RECENT_PROBLEMS}):"]
    if not problems:
        lines.append("  none")
    for e in problems:
        last = (e["exception"] or "").strip().splitlines()[-1:] if e["exception"] else []
        extra = f" ({scrub(last[0], private)})" if last else ""
        lines.append(
            f"  {_when(e['time'])} {e['level']} {e['logger']}: {scrub(e['message'], private)}{extra}"
        )
    return "\n".join(lines) + "\n"
