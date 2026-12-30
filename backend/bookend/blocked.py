"""When Bookend can't use its database, it still starts and says why, on every
page, instead of stopping with only a line in its log (DESIGN-RULES A7.5).

Two things stop it:

- The database was made by a newer Bookend (migrations.TooNew). It's left
  untouched: going back to that Bookend, or restoring a backup made by this
  one, both work.
- The backup made before an upgrade failed (migrations.BackupFailed), so the
  upgrade never ran and the database is as the older Bookend left it.

Then every page is one plain page with what happened and what to do, every
API answer is a 503 with the same words in ``detail`` (the phone and TV apps
show it), and the health check says not ok. Nothing else runs: no matching,
no collections, no daily chores, and nothing reads or writes the database.
"""

from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from datetime import datetime

from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__, pagepolicy
from .migrations import LATEST, BackupFailed, TooNew

GUIDE_URL = "https://wiki.mrjustin.studio/bookend/install"
NO_STORE = [(b"cache-control", b"no-store")]


@dataclass(frozen=True)
class Problem:
    code: str  # "database_too_new" or "backup_failed"
    title: str
    lines: tuple[str, ...]
    steps: tuple[str, ...]
    message: str  # one line, for API answers and the log
    details: str = ""
    links: tuple[tuple[str, str], ...] = field(default_factory=tuple)


def _when(created: str | None) -> str:
    """ "Dec 29, 2026, 1:04 PM" in the server's time zone."""
    if not created:
        return ""
    try:
        d = datetime.fromisoformat(created).astimezone()
    except ValueError:
        return ""
    return f"{d:%b} {d.day}, {d.year}, {d.strftime('%I:%M %p').lstrip('0')}"


def too_new(error: TooNew) -> Problem:
    from .services import backups

    try:
        saved = backups.last_before_upgrade()
    except OSError:
        saved = None
    if saved:
        made = _when(saved.get("created"))
        where = (
            f"Bookend made one before the upgrade{', on ' + made if made else ''}: its name ends in"
            " “before-upgrade.zip”, in the backups folder inside Bookend's data folder."
        )
    else:
        where = "Backups are in the backups folder inside Bookend's data folder."
    return Problem(
        code="database_too_new",
        title="Bookend can't open this database",
        lines=(
            f"It was made by a newer Bookend (database version {error.found}). This is Bookend"
            f" {__version__}, which knows database versions up to {LATEST}.",
            "Bookend has left the database untouched, so nothing is lost.",
        ),
        steps=(
            "To keep everything as it is now, run the newer Bookend again: put its version back where you"
            " set Bookend's image (or use :latest), then start it.",
            f"To stay on Bookend {__version__}, put back a backup made before the upgrade. {where}",
        ),
        message=str(error),
        links=((GUIDE_URL, "How to update Bookend or go back to an older one"),),
    )


def backup_failed(error: BackupFailed) -> Problem:
    return Problem(
        code="backup_failed",
        title="Bookend didn't upgrade its database",
        lines=(
            f"This Bookend needs to upgrade the database (from version {error.found} to {LATEST}), and it"
            " always makes a backup first. The backup couldn't be made, so Bookend left the database as it"
            " was.",
        ),
        steps=(
            "Check there's free space where Bookend keeps its data, and that Bookend can write to its data"
            " folder (and the backups folder inside it).",
            "Restart Bookend. It makes the backup, then upgrades.",
        ),
        message=str(error),
        details=error.reason,
        links=((GUIDE_URL, "Install and update guide"),),
    )


def problem_for(error: Exception) -> Problem:
    return too_new(error) if isinstance(error, TooNew) else backup_failed(error)


# Shared surfaces (DESIGN-RULES A1.2) and Bookend's sky accent, light and dark.
STYLE = """
:root { color-scheme: light dark; --page:#f4f4f5; --card:#fff; --line:#e4e4e7; --text:#18181b;
  --quiet:#52525b; --accent:#0369a1; }
@media (prefers-color-scheme: dark) { :root { --page:#09090b; --card:#18181b; --line:#27272a;
  --text:#e4e4e7; --quiet:#a1a1aa; --accent:#00a6f4; } }
* { box-sizing: border-box; }
body { margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center; padding:24px;
  background:var(--page); color:var(--text); font:16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto,
  sans-serif; }
main { width:100%; max-width:640px; background:var(--card); border:1px solid var(--line); border-radius:8px;
  padding:28px; }
.brand { margin:0 0 16px; color:var(--accent); font-weight:600; font-size:20px; }
h1 { margin:0 0 12px; font-size:24px; line-height:1.25; }
h2 { margin:20px 0 8px; font-size:16px; }
p, li { margin:0 0 10px; }
ol { margin:0; padding-left:22px; }
a { color:var(--accent); }
details { margin-top:16px; color:var(--quiet); font-size:14px; }
summary { cursor:pointer; }
code { font-family:ui-monospace, Consolas, monospace; font-size:13px; overflow-wrap:anywhere; }
.foot { margin:20px 0 0; color:var(--quiet); font-size:14px; }
"""


def render(problem: Problem) -> str:
    e = html.escape
    lines = "".join(f"<p>{e(x)}</p>" for x in problem.lines)
    steps = "".join(f"<li>{e(x)}</li>" for x in problem.steps)
    links = "".join(
        f'<p><a href="{e(url)}" rel="noreferrer">{e(label)}</a></p>' for url, label in problem.links
    )
    details = (
        f"<details><summary>Show details</summary><p><code>{e(problem.details)}</code></p></details>"
        if problem.details
        else ""
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        f"<title>{e(problem.title)} · Bookend</title><style>{STYLE}</style></head><body><main>"
        f'<p class="brand">Bookend</p><h1>{e(problem.title)}</h1>{lines}'
        f"<h2>What to do</h2><ol>{steps}</ol>{links}{details}"
        f'<p class="foot">Bookend {e(__version__)} · The same message is in Bookend\'s log.</p>'
        "</main></body></html>"
    )


class BlockedPages:
    """While ``app.state.blocked`` holds a Problem, answers every request
    with it: the page for the web, a 503 for the API and the health check."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        problem: Problem | None = None
        if scope["type"] in ("http", "websocket") and "app" in scope:
            problem = getattr(scope["app"].state, "blocked", None)
        if problem is None:
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1013})
            return
        path = scope["path"]
        policy: list[tuple[bytes, bytes]] = []
        if path == "/api/system/health":
            body = json.dumps({"ok": False, "version": __version__}).encode()
            kind = b"application/json"
        elif path == "/api" or path.startswith("/api/"):
            body = json.dumps({"detail": problem.message, "code": problem.code}).encode()
            kind = b"application/json"
        else:
            page = render(problem)
            body = page.encode()
            kind = b"text/html; charset=utf-8"
            policy = [(b"content-security-policy", pagepolicy.for_page(page).encode())]
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", kind),
                    (b"content-length", str(len(body)).encode()),
                    *NO_STORE,
                    *policy,
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
