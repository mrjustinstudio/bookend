"""The Apple TV's fireplace films.

- ``GET /api/tv/fires/{name}``: one fireplace's film, for anyone signed in,
  in pieces as the TV asks for them (byte ranges), so it starts at once and
  loops forever.

The TV app keeps the list of fires and scenes (no default: each viewer picks one);
the server serves any film whose name is plain lowercase letters, digits and dashes.
The films live in the data folder, as ``tv/fires/<name>.mp4``, so they can
be changed or added without a new server.
Without a film the TV shows a soft glow instead.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..auth import current_account
from ..config import settings
from ..models import Account
from ..words import keep, tr

router = APIRouter(prefix="/tv", tags=["tv"])

# A film's name: lowercase letters, digits and dashes, starting with a letter or digit (no
# dots or slashes, so it never leaves the films' folder).
FIRE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
FIRE_FOLDER = Path("tv") / "fires"
NO_FILM = keep("There's no film for that fireplace on this server yet.")


def fire_path(name: str) -> Path:
    return settings.data_dir / FIRE_FOLDER / f"{name}.mp4"


@router.get("/fires/{name}")
# HEAD answers too, as before; it's left out of the API description so the two
# don't share one name there.
@router.head("/fires/{name}", include_in_schema=False)
def fire_film(name: str, _: Account = Depends(current_account)) -> FileResponse:
    if not FIRE_NAME.fullmatch(name):
        raise HTTPException(status_code=404, detail=tr(NO_FILM))
    p = fire_path(name)
    # Reviewed (CodeQL path-injection): the name matched FIRE_NAME above (lowercase letters,
    # digits and dashes, no dots or slashes), so the path stays in the films' folder.
    # codeql[py/path-injection]
    if not p.is_file():
        raise HTTPException(status_code=404, detail=tr(NO_FILM))
    # A day in the TV's cache: the films rarely change.
    # Reviewed (CodeQL path-injection): the same checked name.
    # codeql[py/path-injection]
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "private, max-age=86400"})
