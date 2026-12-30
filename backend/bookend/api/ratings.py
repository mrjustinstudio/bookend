"""The admin Ratings page: every title, what each source says about its age,
the rating Bookend chose, and setting it by hand (services/ratings.py)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_sign_in, require_admin
from ..db import get_session
from ..models import Account, SignIn, TitleRating
from ..services import (
    connections,
    everything,
    library,
    limits,
    music,
    podcasts,
    rating_lookups,
    ratings,
    signin,
)
from ..services.abs import AbsError
from ..words import tr
from .comics import with_kavita
from .common import abs_args, abs_problem, signed_out
from .music import with_navidrome

router = APIRouter(prefix="/admin/ratings", tags=["ratings"])

Kind = Literal["book", "podcast", "comic", "music"]
Level = Literal["kids", "teen", "adult"]
Show = Literal["all", "disagree", "unrated", "by_hand", "kids", "teen", "adult"]


class Title(BaseModel):
    ref: str = Field(min_length=1, max_length=64)
    title: str = Field("", max_length=500)


class ByHand(BaseModel):
    kind: Kind
    items: list[Title] = Field(min_length=1, max_length=500)
    # None: go back to what the sources say.
    rating: Level | None


class Words(BaseModel):
    kids: list[str] = Field(default_factory=list, max_length=ratings.MAX_WORDS)
    teen: list[str] = Field(default_factory=list, max_length=ratings.MAX_WORDS)
    adult: list[str] = Field(default_factory=list, max_length=ratings.MAX_WORDS)


class Rules(BaseModel):
    kavita: dict[str, Level | None] = Field(default_factory=dict, max_length=20)
    explicit: Level | None = "adult"
    google_mature: Level | None = "adult"
    music_explicit: Level | None = "teen"
    music_clean: Level | None = "kids"
    words: Words = Field(default_factory=Words)


class Unrated(BaseModel):
    books: bool = False
    podcasts: bool = False
    comics: bool = False
    music: bool = False


class Standards(BaseModel):
    rules: Rules | None = None
    unrated: Unrated | None = None


def _books(request: Request, db: Session, row: SignIn) -> list[tuple[dict, dict]]:
    """Every book the admin's own Audiobookshelf account sees, unlimited."""
    try:
        return signin.call_abs(
            db, row, lambda abs_: everything.book_items(abs_, -row.account_id), **abs_args(request)
        )
    except signin.SignedOut:
        raise signed_out() from None
    except AbsError as e:
        raise abs_problem(e) from None


def _shows(request: Request, db: Session, row: SignIn) -> list[dict]:
    """Every podcast the admin's own Audiobookshelf account sees, unlimited."""
    try:
        return signin.call_abs(db, row, podcasts.every_show, **abs_args(request))
    except signin.SignedOut:
        raise signed_out() from None
    except AbsError as e:
        raise abs_problem(e) from None


def _titles(request: Request, db: Session, row: SignIn, kind: str) -> list[dict]:
    """Each title of a kind: {ref, title, author, cover, live}."""
    if kind == "book":
        out = []
        for item, _lib in _books(request, db, row):
            c = library.card(item, {})
            out.append(
                {
                    "ref": c["id"],
                    "title": c["title"],
                    "author": c["author"],
                    "cover": c["cover"],
                    "live": item,
                }
            )
        return out
    if kind == "podcast":
        out = []
        for item in _shows(request, db, row):
            c = podcasts.show_card(item)
            out.append(
                {
                    "ref": c["id"],
                    "title": c["title"],
                    "author": c["author"],
                    "cover": c["cover"],
                    "live": item,
                }
            )
        return out
    if kind == "music":
        albums = with_navidrome(request, db, music.every_album)
        return [
            {
                "ref": str(a.get("id")),
                "title": a.get("name") or "Untitled",
                "author": a.get("artist"),
                "cover": music.cover(a.get("coverArt") or a.get("id")),
                "live": {"navidrome": music.explicit_of(a)},
            }
            for a in albums
            if a.get("id")
        ]
    series = with_kavita(request, db, everything.comic_series)
    return [
        {
            "ref": str(s["id"]),
            "title": s["title"],
            "author": s.get("library"),
            "cover": s.get("cover"),
            "live": None,
        }
        for s in series
    ]


def _fits(row: dict, show: str) -> bool:
    if show == "all":
        return True
    if show == "disagree":
        return row["disagree"]
    if show == "unrated":
        return row["rating"] is None
    if show == "by_hand":
        return row["by_hand"]
    return row["rating"] == show


@router.get("")
def get_ratings(
    request: Request,
    kind: Kind = "book",
    show: Show = "all",
    q: str = Query("", max_length=200),
    page: int = Query(1, ge=1, le=10_000),
    size: int = Query(50, ge=1, le=200),
    _: Account = Depends(require_admin),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    rules = ratings.standards(db)["rules"]
    kept = {r.ref: r for r in db.scalars(select(TitleRating).where(TitleRating.kind == kind))}
    rows = []
    for t in _titles(request, db, row, kind):
        rows.append(
            {k: v for k, v in t.items() if k != "live"}
            | ratings.explain(kind, t["ref"], t["live"], kept.get(t["ref"]), rules)
        )
    counts = {
        s: sum(1 for r in rows if _fits(r, s))
        for s in ("all", "disagree", "unrated", "by_hand", "kids", "teen", "adult")
    }
    words = q.strip().casefold()
    shown = [
        r
        for r in rows
        if _fits(r, show) and (not words or words in f"{r['title']} {r.get('author') or ''}".casefold())
    ]
    shown.sort(key=lambda r: (r["title"] or "").casefold())
    return {
        "items": shown[(page - 1) * size : page * size],
        "page": page,
        "pages": max(1, -(-len(shown) // size)),
        "total": len(shown),
        "counts": counts,
    }


@router.put("")
def set_ratings(
    body: ByHand, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    n = ratings.set_by_hand(
        db,
        body.kind,
        [t.ref for t in body.items],
        body.rating,
        admin.username,
        {t.ref: t.title for t in body.items},
    )
    limits.forget()
    return {"changed": n}


def _standards_out(db: Session) -> dict:
    try:
        connections.key_for(db, connections.GOOGLE_BOOKS)
        google = True
    except connections.NotConnected:
        google = False
    return {
        **ratings.standards(db),
        "levels": [{"id": level, "name": tr(ratings.NAMES[level])} for level in ratings.LEVELS],
        "kavita_names": {str(n): tr(ratings.KAVITA[n]) for n in ratings.KAVITA_RATED},
        "sources": {k: tr(v) for k, v in ratings.SOURCES.items()},
        "google_connected": google,
        # The kinds whose server is connected (comics need Kavita).
        "ready": ["book", "podcast"]
        + (["comic"] if "comics" in limits.ready_kinds(db) else [])
        + (["music"] if "music" in limits.ready_kinds(db) else []),
        "lookups": rating_lookups.state(),
    }


@router.get("/standards")
def get_standards(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return _standards_out(db)


@router.put("/standards")
def put_standards(
    body: Standards, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    ratings.save_standards(
        db,
        body.rules.model_dump() if body.rules else None,
        body.unrated.model_dump() if body.unrated else None,
    )
    limits.forget()
    return _standards_out(db)


@router.post("/look-up")
def look_up_now(
    request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    """Ask Kavita, Open Library (and Google Books) now, in the background."""
    started = rating_lookups.start_in_background(
        abs_transport=getattr(request.app.state, "abs_transport", None),
        kavita_transport=getattr(request.app.state, "kavita_transport", None),
    )
    if not started:
        raise HTTPException(status_code=409, detail=tr("Bookend is already looking titles up."))
    return _standards_out(db)
