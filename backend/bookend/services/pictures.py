"""Pictures people put up as covers: a book's or comic's own cover that only
they see, a picture for a collection, and the shared gallery of what everyone
has put up for each one.

Every picture is checked, turned upright, stripped of what it says about
itself (such as where a photo was taken), shrunk to at most 2000 pixels and
kept as WebP in the data folder. The person's choices then show wherever the
book or comic does: `rewrite` swaps the cover addresses in the server's
answers for the chosen pictures."""

from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import threading
import time
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Picture, PictureChoice
from ..words import tr
from .covers import MAX_PICTURE, PictureError, picture_kind
from .versions import TimedCache

LONGEST = 2000  # pixels, the longest side kept
# Anything bigger is turned away before it's read. A JPEG is read at a
# fraction of its size (Image.draft); a PNG, WebP or GIF is read whole, and a
# small file can hold a huge one, so those have a lower limit.
MAX_PIXELS = 60_000_000
MAX_PIXELS_WHOLE = 16_000_000
MIN_SIDE = 32
GALLERY = 60  # most pictures one book's gallery shows
TARGET = re.compile(
    r"^(abs:[A-Za-z0-9_-]{1,64}|kavita:([1-9]\d{0,9}|order-[0-9a-f]{12})|(shared|mine):[A-Za-z0-9_-]{1,64})$"
)
ITEM_COVER = re.compile(r"^/api/items/([A-Za-z0-9_-]{1,64})/cover(\?.*)?$")
COMIC_COVER = re.compile(r"^/api/comics/series/([1-9]\d{0,9}|order-[0-9a-f]{12})/cover(\?.*)?$")

_sized = TimedCache(3600, size=400)  # (picture, width) -> bytes
_mine = TimedCache(300, size=500)  # account -> {target: picture id}
_lock = threading.Lock()
# Two pictures read at a time (each can take ~100 MB while it's read); the
# others wait their turn.
_reading = threading.BoundedSemaphore(2)


def folder() -> Path:
    path = settings.data_dir / "pictures"
    path.mkdir(parents=True, exist_ok=True)
    return path


def address(picture_id: str) -> str:
    return f"/api/pictures/{picture_id}"


def prepare(content: bytes) -> tuple[bytes, int, int]:
    """A picture made safe to keep: WebP, upright, at most 2000 pixels, with
    nothing in it but the picture."""
    if len(content) > MAX_PICTURE:
        raise PictureError(tr("That picture is bigger than 10 MB."), 413)
    if picture_kind(content) is None:
        raise PictureError(tr("That isn't a picture (JPEG, PNG, WebP or GIF)."), 415)
    try:
        with _reading, Image.open(io.BytesIO(content)) as img:
            if img.format not in ("JPEG", "PNG", "WEBP", "GIF"):
                raise PictureError(tr("That isn't a picture (JPEG, PNG, WebP or GIF)."), 415)
            w, h = img.size
            if w * h > (MAX_PIXELS if img.format == "JPEG" else MAX_PIXELS_WHOLE):
                raise PictureError(tr("That picture has too many pixels to use."), 413)
            if min(w, h) < MIN_SIDE:
                raise PictureError(tr("That picture is too small to use as a cover."), 422)
            img.seek(0)  # a moving picture's first frame
            if img.format == "JPEG":
                img.draft(None, (LONGEST, LONGEST))  # read at 1/2, 1/4 or 1/8 when that's still big enough
            # Made small first, then turned upright: the copies are of the small one.
            clear = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
            out = img if img.mode == ("RGBA" if clear else "RGB") else img.convert("RGBA" if clear else "RGB")
            out.thumbnail((LONGEST, LONGEST), Image.Resampling.LANCZOS)
            out = ImageOps.exif_transpose(out) or out
            out.info = {}  # nothing about the camera or the place
            buf = io.BytesIO()
            out.save(buf, "WEBP", quality=88, method=4)
            return buf.getvalue(), out.width, out.height
    except PictureError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as e:
        raise PictureError(tr("Bookend couldn't read that picture."), 415) from e


def _now() -> int:
    return int(time.time())


def forget(account_id: int | None = None) -> None:
    """Read the person's (or with None everyone's) choices again next time."""
    with _lock:
        _mine.drop(account_id)


def add(db: Session, account_id: int, target: str, content: bytes) -> Picture:
    """Keep a picture for `target` in the shared gallery. The same picture
    put up again for the same thing is the one already there."""
    data, width, height = prepare(content)
    file = hashlib.sha256(data).hexdigest()
    same = db.scalar(select(Picture).where(Picture.target == target, Picture.file == file))
    if same is not None:
        return same
    path = folder() / f"{file}.webp"
    if not path.exists():
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    row = Picture(
        id=secrets.token_hex(16),
        target=target,
        file=file,
        width=width,
        height=height,
        size=len(data),
        account_id=account_id,
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return row


def read(db: Session, picture_id: str, width: int | None = None) -> bytes | None:
    row = db.get(Picture, picture_id)
    if row is None:
        return None
    path = folder() / f"{row.file}.webp"
    if not path.exists():
        return None
    if not width or width >= max(row.width, row.height):
        return path.read_bytes()
    key = (row.file, width)
    kept = _sized.get(key)
    if kept is None:
        with Image.open(path) as img:
            img.thumbnail((width, width), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, "WEBP", quality=85, method=4)
            kept = buf.getvalue()
        _sized.put(key, kept)
    return kept


def gallery(db: Session, account_id: int, targets: list[str], is_admin: bool) -> list[dict]:
    """The pictures everyone has put up for these targets (a book's copies),
    newest first. Whose they are stays hidden; `yours` says which the person
    can take down (an admin can take down any)."""
    rows = db.scalars(
        select(Picture)
        .where(Picture.target.in_(targets))
        .order_by(Picture.created_at.desc(), Picture.id)
        .limit(GALLERY)
    ).all()
    return [
        {
            "id": r.id,
            "picture": address(r.id),
            "width": r.width,
            "height": r.height,
            "yours": r.account_id == account_id,
            "can_remove": is_admin or r.account_id == account_id,
        }
        for r in rows
    ]


def choice(db: Session, account_id: int | None, target: str) -> str | None:
    return db.scalar(
        select(PictureChoice.picture_id).where(
            PictureChoice.target == target,
            PictureChoice.account_id.is_(None)
            if account_id is None
            else PictureChoice.account_id == account_id,
        )
    )


def choose(db: Session, account_id: int | None, targets: list[str], picture_id: str | None) -> None:
    """Make `picture_id` the person's picture for every target (a book's
    copies), or with None go back to the usual cover. With no account: the
    picture everyone sees (an admin, for a shared collection)."""
    who = PictureChoice.account_id.is_(None) if account_id is None else PictureChoice.account_id == account_id
    db.execute(delete(PictureChoice).where(who, PictureChoice.target.in_(targets)))
    if picture_id is not None:
        for t in targets:
            db.add(PictureChoice(account_id=account_id, target=t, picture_id=picture_id, updated_at=_now()))
    db.commit()
    forget(account_id)


def remove(db: Session, picture_id: str) -> None:
    """Take a picture down: from the gallery and from everyone who chose it.
    Its file goes too unless another gallery has the same picture."""
    row = db.get(Picture, picture_id)
    if row is None:
        return
    file = row.file
    db.execute(delete(PictureChoice).where(PictureChoice.picture_id == picture_id))
    db.delete(row)
    db.commit()
    forget()
    if db.scalar(select(Picture.id).where(Picture.file == file).limit(1)) is None:
        (folder() / f"{file}.webp").unlink(missing_ok=True)
        _sized.drop()


def mine(db: Session, account_id: int) -> dict[str, str]:
    """The person's own choices, {target: picture id}, kept until they change."""
    with _lock:
        kept = _mine.get(account_id)
    if kept is not None:
        return kept
    rows = db.execute(
        select(PictureChoice.target, PictureChoice.picture_id).where(PictureChoice.account_id == account_id)
    ).all()
    kept = {str(t): str(p) for t, p in rows}
    with _lock:
        _mine.put(account_id, kept)
    return kept


def artwork(db: Session, account_id: int, target: str) -> str | None:
    """A collection's picture for this person: their own, else the one an
    admin chose for everyone."""
    pid = mine(db, account_id).get(target) or choice(db, None, target)
    return address(pid) if pid else None


def _swap(value: str, chosen: dict[str, str]) -> str:
    m = ITEM_COVER.match(value)
    if m and (pid := chosen.get(f"abs:{m.group(1)}")):
        return address(pid)
    m = COMIC_COVER.match(value)
    if m and (pid := chosen.get(f"kavita:{m.group(1)}")):
        return address(pid)
    return value


def _walk(data, chosen: dict[str, str]):
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            if k == "cover" and isinstance(v, str):
                out[k] = _swap(v, chosen)
            elif k == "covers" and isinstance(v, list):
                out[k] = [_swap(x, chosen) if isinstance(x, str) else x for x in v]
            else:
                out[k] = _walk(v, chosen)
        return out
    if isinstance(data, list):
        return [_walk(x, chosen) for x in data]
    return data


def rewrite(body: bytes, chosen: dict[str, str]) -> bytes:
    """A JSON answer with the person's chosen pictures in place of the
    covers of the books and comics they chose them for."""
    if not chosen or (b"/cover" not in body):
        return body
    try:
        data = json.loads(body)
    except ValueError:
        return body
    return json.dumps(_walk(data, chosen), separators=(",", ":"), ensure_ascii=False).encode()
