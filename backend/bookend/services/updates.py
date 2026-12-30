"""Is there a newer Bookend? Once a day, if admins leave the check on.

The only thing sent is a plain request for Bookend's releases on GitHub,
with no sign-in and nothing about the server or its people (the User-Agent
just says Bookend, which GitHub asks for). Pre-releases (a tag with a hyphen,
like v1.0.0-beta.2) are never offered, but a server running one hears of the
full release it leads to (1.0.0 for 1.0.0-beta.2) and anything newer. When GitHub can't be reached the last
answer stays and nothing is shown: an offline server just doesn't hear.

What's kept: each full release's version, name, date, page and change notes,
so System > Updates can show what's new without leaving Bookend
(DESIGN-RULES A7). Bookend never updates itself.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx
from sqlalchemy.orm import Session

from .. import __version__
from ..models import Setting

log = logging.getLogger(__name__)

RELEASES_API = "https://api.github.com/repos/mrjustinstudio/bookend/releases"
# One page of releases is plenty: the newest 30, of which the full ones are kept.
LIST_URL = f"{RELEASES_API}?per_page=30"
RELEASES_URL = "https://github.com/mrjustinstudio/bookend/releases"
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
CHECK, FOUND = "updates.check", "updates.found"
DAY = 24 * 3600
VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
KEEP = 20  # releases kept with their notes
NOTES_MOST = 20_000  # characters of one release's notes


def parse(version: str) -> tuple[int, int, int] | None:
    """(major, minor, patch) for a release version; None for anything else,
    pre-releases included."""
    m = VERSION.match((version or "").strip())
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def is_newer(found: str, running: str | None = None) -> bool:
    """Whether the full release `found` is newer than `running` (this server's version when
    not given). The full release of a beta someone runs (1.2.3 for 1.2.3-beta.1) is newer."""
    text = (__version__ if running is None else running).strip()
    a, b = parse(found), parse(text.split("-")[0])
    return bool(a and b and (a > b or ("-" in text and a == b)))


def enabled(db: Session) -> bool:
    row = db.get(Setting, CHECK)
    return row is None or row.value == "1"


def set_enabled(db: Session, on: bool) -> None:
    db.merge(Setting(key=CHECK, value="1" if on else "0"))
    db.commit()


def _found(db: Session) -> dict:
    row = db.get(Setting, FOUND)
    try:
        return json.loads(row.value) if row is not None else {}
    except ValueError:
        return {}


def summary(db: Session) -> dict:
    """What the status page, the admins' banner and the System badge show
    (the notes themselves are in releases())."""
    found = _found(db)
    on = enabled(db)
    latest = found.get("version")
    newer = bool(on and latest and is_newer(latest))
    behind = sum(1 for r in found.get("releases") or [] if is_newer(r.get("version", ""))) if on else 0
    return {
        "enabled": on,
        "running": __version__,
        "checked_at": found.get("checked_at"),
        "latest": latest,
        "newer": newer,
        # How many releases are newer than this one (the count by System).
        "behind": max(behind, 1) if newer else 0,
        "url": found.get("url") if newer else None,
        "releases_url": RELEASES_URL,
    }


def releases(db: Session) -> dict:
    """System > Updates: every kept release, newest first, with its notes,
    which one this Bookend is, and which are newer."""
    found = _found(db)
    out = []
    for r in found.get("releases") or []:
        version = r.get("version", "")
        out.append({**r, "current": version == __version__, "newer": is_newer(version)})
    return {**summary(db), "releases": out}


def _release(data: Any) -> dict | None:
    """One release from GitHub's answer, or None for a pre-release, a draft or
    anything odd."""
    if not isinstance(data, dict):
        return None
    tag = str(data.get("tag_name") or "")
    if data.get("prerelease") or data.get("draft") or "-" in tag or parse(tag) is None:
        return None
    url = str(data.get("html_url") or "")
    if not url.startswith(RELEASES_URL + "/"):
        url = RELEASES_URL
    notes = data.get("body")
    published = data.get("published_at")
    return {
        "version": tag.lstrip("v"),
        "url": url,
        "name": str(data.get("name") or "")[:200],
        "published_at": published if isinstance(published, str) else None,
        "notes": notes[:NOTES_MOST] if isinstance(notes, str) else "",
    }


def ask_github(transport: Any = None) -> dict | None:
    """The newest full release and the newest few with their notes, or None
    when GitHub can't say (offline, nothing released yet, only pre-releases,
    an odd answer)."""
    try:
        with httpx.Client(
            timeout=TIMEOUT,
            transport=transport,
            follow_redirects=False,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "Bookend"},
        ) as client:
            r = client.get(LIST_URL)
        if r.status_code != 200:
            return None
        data = r.json()
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    found, seen = [], set()
    for x in (_release(d) for d in data):
        if x is not None and x["version"] not in seen:
            seen.add(x["version"])
            found.append(x)
    if not found:
        return None
    found.sort(key=lambda x: parse(x["version"]), reverse=True)
    newest = found[0]
    return {"version": newest["version"], "url": newest["url"], "releases": found[:KEEP]}


def check(db: Session, transport: Any = None, now: float | None = None) -> dict:
    """Ask GitHub now and keep the answer (a failed check keeps the last one)."""
    now = now if now is not None else time.time()
    release = ask_github(transport)
    found = _found(db)
    found["checked_at"] = int(now)
    if release is not None:
        found.update(release)
        if is_newer(release["version"]):
            log.info("Bookend %s is out (this is %s)", release["version"], __version__)
    else:
        log.debug("Update check: no answer from GitHub")
    db.merge(Setting(key=FOUND, value=json.dumps(found)))
    db.commit()
    return summary(db)


def run_daily(db: Session, transport: Any = None, now: float | None = None) -> dict | None:
    """The day's check, when it's on and a day has passed."""
    now = now if now is not None else time.time()
    if not enabled(db):
        return None
    last = _found(db).get("checked_at")
    if last is not None and now - last < DAY - 600:
        return None
    return check(db, transport, now)
