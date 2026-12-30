"""The setup checklist (DESIGN-RULES A6): one step per connection on the
Connections page, each done, skipped or still to do, and whether the admins
hid the "Setup not finished" strip.

Nothing here is a new table: the skipped steps and the two flags live in the
settings key/value store, so a database made before this knows nothing about
them and simply starts with every step to do.
"""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from ..models import Connection, Setting
from ..words import keep, tr
from . import connections, kindle

SKIPPED, HIDDEN, SEEN = "setup.skipped", "setup.hidden", "setup.seen"

# In the order an admin needs them. Each id is also the Connections page card
# the step's button opens (#connect-<id>).
STEPS = [
    {
        "id": connections.ABS_ADMIN,
        "title": keep("Audiobookshelf admin key"),
        "why": keep(
            "Lets Bookend manage people on the Users page, delete an account when its owner asks, and match new audiobooks."
        ),
        "optional": False,
    },
    {
        "id": connections.KAVITA,
        "title": keep("Kavita key"),
        "why": keep("Comics, manga and magazines from Kavita."),
        "optional": True,
    },
    {
        "id": connections.BINDARR,
        "title": keep("Bindarr key"),
        "why": keep("Automatic collections from Bindarr’s lists."),
        "optional": True,
    },
    {
        "id": connections.NAVIDROME,
        "title": "Navidrome",
        "why": keep("Music from Navidrome."),
        "optional": True,
    },
    {
        "id": "mail",
        "title": keep("Email, for Send to Kindle"),
        "why": keep("Lets people send books to their Kindle."),
        "optional": True,
    },
    {
        "id": connections.GOOGLE_BOOKS,
        "title": keep("Google Books key"),
        "why": keep("Helps age ratings: asks Google Books whether a book is for adults."),
        "optional": True,
    },
]
STEP_IDS = {s["id"] for s in STEPS}
REQUIRED = {s["id"] for s in STEPS if not s["optional"]}


def _skipped(db: Session) -> list[str]:
    row = db.get(Setting, SKIPPED)
    try:
        found = json.loads(row.value) if row and row.value else []
    except ValueError:
        return []
    return [s for s in found if s in STEP_IDS] if isinstance(found, list) else []


def _flag(db: Session, key: str) -> bool:
    row = db.get(Setting, key)
    return bool(row and row.value == "1")


def _state(db: Session, step: str) -> str:
    if step == "mail":
        return "done" if kindle.mail_ready(kindle.get_settings(db)) else "todo"
    row = db.get(Connection, step)
    if row is None:
        return "todo"
    return "done" if row.ok else "broken"


def summary(db: Session) -> dict:
    """Every step with its state ("done", "broken": saved but not working,
    "skipped" or "todo"), how many are left, and the two flags."""
    skipped = set(_skipped(db))
    steps = []
    for step in STEPS:
        state = _state(db, step["id"])
        if state == "todo" and step["id"] in skipped:
            state = "skipped"
        steps.append({**step, "title": tr(step["title"]), "why": tr(step["why"]), "state": state})
    left = sum(1 for s in steps if s["state"] in ("todo", "broken"))
    return {
        "steps": steps,
        "left": left,
        # Nothing connected at all: a brand-new Bookend.
        "fresh": not any(s["state"] in ("done", "broken") for s in steps),
        "hidden": _flag(db, HIDDEN),
        "seen": _flag(db, SEEN),
    }


def skip(db: Session, step: str, skipped: bool) -> dict:
    found = [s for s in _skipped(db) if s != step]
    if skipped:
        found.append(step)
    db.merge(Setting(key=SKIPPED, value=json.dumps(found)))
    db.commit()
    return summary(db)


def set_flag(db: Session, key: str, on: bool) -> dict:
    db.merge(Setting(key=key, value="1" if on else "0"))
    db.commit()
    return summary(db)
