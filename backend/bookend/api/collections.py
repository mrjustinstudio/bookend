"""Collections: shared ones (admins make them; they live in Audiobookshelf),
everyone's own ones (only they see them), automatic ones (admins' rules) and
Kavita's comic collections."""

from __future__ import annotations

import json
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import current_sign_in, require_admin
from ..db import get_session
from ..models import Account, CollectionRule, SignIn
from ..services import collections, collector, connections, limits, versions
from ..services.abs import AbsClient
from ..services.bindarr import BindarrError
from ..words import tr
from .bounds import RowId
from .comics import KavitaId, comics_reader, with_kavita
from .common import as_this_person
from .library import PICTURE_CACHE, _comics_for

router = APIRouter(tags=["collections"])

AbsId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
ItemId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Source = Literal["abs", "kavita"]
Name = Annotated[str, Field(min_length=1, max_length=100)]
About = Annotated[str, Field(max_length=2000)]


class Ref(BaseModel):
    id: ItemId
    source: Source = "abs"


class NewShared(BaseModel):
    name: Name
    description: About = ""
    items: list[ItemId] = Field(min_length=1, max_length=collections.MAX_ITEMS)


class SharedChange(BaseModel):
    name: Name | None = None
    description: About | None = None
    order: list[ItemId] | None = Field(None, max_length=collections.MAX_ITEMS)


class NewMine(BaseModel):
    name: Name
    description: About = ""
    items: list[Ref] = Field(default_factory=list, max_length=collections.MAX_ITEMS)


class MineChange(BaseModel):
    name: Name | None = None
    description: About | None = None
    order: list[Ref] | None = Field(None, max_length=collections.MAX_ITEMS)


class OneItem(BaseModel):
    item_id: ItemId


class RuleIn(BaseModel):
    name: Name
    description: About = ""
    kind: Literal["series", "author", "genre", "tag", "list", "smart"]
    rule: dict = Field(default_factory=dict)
    library_ids: list[ItemId] = Field(default_factory=list, max_length=20)


class RuleChange(BaseModel):
    name: Name | None = None
    description: About | None = None
    rule: dict | None = None
    library_ids: list[ItemId] | None = Field(None, max_length=20)


def _problem(e: collections.CollectionProblem) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


def _shelf(request: Request, db: Session, row: SignIn, abs_: AbsClient, *, comics: bool = True):
    return collections.Shelf(abs_, db, row.account_id, _comics_for(request, db, row) if comics else [])


def _run(request: Request, db: Session, row: SignIn, fn):
    """Call fn(abs_) as the signed-in person; collection troubles become answers."""

    def wrapped(abs_):
        try:
            return fn(abs_)
        except collections.CollectionProblem as e:
            raise _problem(e) from None

    return as_this_person(request, db, row, wrapped)


# --- everyone: the Collections view ----------------------------------------------


@router.get("/collections")
def get_collections(
    request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    """The shared collections and the person's own, each with its count and
    the first covers."""

    def run(abs_):
        shelf = _shelf(request, db, row, abs_)
        return {
            "shared": collections.shared_list(abs_, db, shelf, row.account_id),
            "mine": collections.personal_list(db, shelf, row.account_id),
            "can_share": row.account.is_admin,
        }

    return _run(request, db, row, run)


@router.get("/collections/shared/{cid}")
def get_shared(
    cid: AbsId, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    return _run(
        request,
        db,
        row,
        lambda abs_: collections.shared_detail(
            abs_, db, _shelf(request, db, row, abs_, comics=False), row.account_id, cid
        ),
    )


@router.get("/collections/mine/{cid}")
def get_mine(
    cid: RowId, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    return _run(
        request,
        db,
        row,
        lambda abs_: collections.personal_detail(db, _shelf(request, db, row, abs_), row.account_id, cid),
    )


@router.get("/items/{item_id}/collections")
def get_holding(
    item_id: AbsId,
    request: Request,
    source: Source = Query("abs"),
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Which of the person's collections (and, for admins, which shared ones)
    hold this book, any copy of it."""

    def run(abs_):
        ids = {item_id}
        if source == "abs":
            shelf = _shelf(request, db, row, abs_, comics=False)
            ids |= set(collections._with_copies(shelf, [item_id]))
        return collections.holding(db, abs_, row.account_id, source, ids, shared=row.account.is_admin)

    return _run(request, db, row, run)


# --- everyone: their own collections -----------------------------------------------


@router.post("/collections/mine")
def make_mine(
    body: NewMine,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    def run(abs_):
        made = collections.create_personal(db, row.account_id, body.name.strip(), body.description.strip())
        if body.items:
            shelf = _shelf(request, db, row, abs_)
            for ref in body.items:
                collections.add_personal(db, shelf, row.account_id, made.id, ref.source, ref.id)
        return {"id": str(made.id)}

    return _run(request, db, row, run)


@router.patch("/collections/mine/{cid}")
def change_mine(
    cid: RowId, body: MineChange, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    try:
        collections.change_personal(
            db,
            row.account_id,
            cid,
            name=body.name.strip() if body.name else None,
            description=body.description.strip() if body.description is not None else None,
            order=[(r.source, r.id) for r in body.order] if body.order is not None else None,
        )
    except collections.CollectionProblem as e:
        raise _problem(e) from None
    return {"ok": True}


@router.post("/collections/mine/{cid}/items")
def add_to_mine(
    cid: RowId,
    body: Ref,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    def run(abs_):
        collections.add_personal(
            db,
            _shelf(request, db, row, abs_, comics=body.source == "kavita"),
            row.account_id,
            cid,
            body.source,
            body.id,
        )
        return {"ok": True}

    return _run(request, db, row, run)


@router.delete("/collections/mine/{cid}/items/{source}/{item_id}")
def remove_from_mine(
    cid: RowId,
    source: Source,
    item_id: AbsId,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Take a book out (every copy of it the collection holds)."""

    def run(abs_):
        ids = [item_id]
        if source == "abs":
            ids = collections._with_copies(_shelf(request, db, row, abs_, comics=False), [item_id]) or [
                item_id
            ]
        collections.remove_personal(db, row.account_id, cid, source, ids)
        return {"ok": True}

    return _run(request, db, row, run)


@router.delete("/collections/mine/{cid}")
def delete_mine(
    cid: RowId, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    try:
        collections.delete_personal(db, row.account_id, cid)
    except collections.CollectionProblem as e:
        raise _problem(e) from None
    return {"ok": True}


# --- admins: shared collections ------------------------------------------------------


@router.post("/collections/shared")
def make_shared(
    body: NewShared,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    def run(abs_):
        shelf = _shelf(request, db, row, abs_, comics=False)
        cid = collections.create_shared(
            abs_, shelf, row.account_id, body.name.strip(), body.description.strip(), body.items
        )
        return {"id": cid}

    return _run(request, db, row, run)


@router.patch("/collections/shared/{cid}")
def change_shared(
    cid: AbsId,
    body: SharedChange,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    def run(abs_):
        collections.change_shared(
            abs_,
            _shelf(request, db, row, abs_, comics=False),
            row.account_id,
            cid,
            name=body.name.strip() if body.name else None,
            description=body.description.strip() if body.description is not None else None,
            order=body.order,
        )
        return {"ok": True}

    return _run(request, db, row, run)


@router.post("/collections/shared/{cid}/items")
def add_to_shared(
    cid: AbsId,
    body: OneItem,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    def run(abs_):
        collections.add_shared(
            abs_, _shelf(request, db, row, abs_, comics=False), row.account_id, cid, body.item_id
        )
        return {"ok": True}

    return _run(request, db, row, run)


@router.delete("/collections/shared/{cid}/items/{item_id}")
def remove_from_shared(
    cid: AbsId,
    item_id: AbsId,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    def run(abs_):
        collections.remove_shared(
            abs_, _shelf(request, db, row, abs_, comics=False), row.account_id, cid, item_id
        )
        return {"ok": True}

    return _run(request, db, row, run)


@router.delete("/collections/shared/{cid}")
def delete_shared(
    cid: AbsId,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    def run(abs_):
        collections.delete_shared(abs_, row.account_id, cid)
        return {"ok": True}

    return _run(request, db, row, run)


# --- admins: automatic collections -----------------------------------------------------


def _rule(db: Session, rule_id: int) -> CollectionRule:
    row = db.get(CollectionRule, rule_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("That automatic collection isn't there any more."))
    return row


def _check(kind: str, rule: dict) -> None:
    try:
        collections.check_rule(kind, rule)
    except collections.CollectionProblem as e:
        raise _problem(e) from None
    if len(json.dumps(rule)) > 10_000:
        raise HTTPException(status_code=422, detail=tr("That rule is too long."))


def _run_rules(request: Request, db: Session, only: int | None = None, *, quiet: bool = False) -> dict:
    """Run the automatic collections now. `quiet`: a missing key is said in
    the answer (the rule is kept and runs once the key is added)."""
    try:
        return collector.run_all(
            db,
            abs_transport=getattr(request.app.state, "abs_transport", None),
            bindarr_transport=getattr(request.app.state, "bindarr_transport", None),
            only=only,
        )
    except connections.NotConnected as e:
        if quiet:
            return {"ran": 0, "problems": 0, "problem": str(e)}
        raise HTTPException(status_code=503, detail=str(e)) from None


@router.get("/admin/collection-rules")
def get_rules(
    request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    """The automatic collections, and Bindarr's lists for list collections
    (None when Bindarr isn't connected)."""
    try:
        lists = collector.bindarr_lists(db, getattr(request.app.state, "bindarr_transport", None))
        lists_problem = None
    except BindarrError as e:
        lists, lists_problem = [], str(e)
    rows = db.scalars(select(CollectionRule).order_by(func.lower(CollectionRule.name)))
    # Reviewed (CodeQL stack-trace-exposure): the text is str() of AbsError, BindarrError or
    # NotConnected, which only ever hold Bookend's own sentences (tr(...)), never a library's
    # exception or a trace; Audiobookshelf's own words stay in AbsError.body.
    # tests/test_security.py checks every raise of them.
    # codeql[py/stack-trace-exposure]
    return {
        "rules": [collections.rule_out(r) for r in rows],
        "lists": lists,
        "lists_problem": lists_problem,
        "smart_fields": list(collections.SMART_FIELDS),
    }


@router.post("/admin/collection-rules/preview")
def preview_rule(
    body: RuleIn,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    """What a rule would pick, before it's saved: how many books and the first titles."""
    _check(body.kind, body.rule)

    def run(abs_):
        books = collections.every_book(abs_, body.library_ids or None)
        wanted = None
        if body.kind == "list":
            try:
                wanted = collector._list_books(
                    db, body.rule["list_id"], getattr(request.app.state, "bindarr_transport", None)
                )
            except (BindarrError, connections.NotConnected) as e:
                raise HTTPException(status_code=502, detail=str(e)) from None
        picked = collections.matches(body.kind, body.rule, books, wanted=wanted)
        cards = versions.group(
            [
                {"id": b["id"], "title": b["title"], "author": ", ".join(b["authors"]), "isbn": b["isbn"]}
                for b in picked
            ]
        )
        return {"count": len(cards), "titles": [versions.clean_title(c["title"]) for c in cards[:20]]}

    return as_this_person(request, db, row, run)


@router.post("/admin/collection-rules")
def make_rule(
    body: RuleIn,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    _check(body.kind, body.rule)
    if db.scalar(select(CollectionRule).where(func.lower(CollectionRule.name) == body.name.strip().lower())):
        raise HTTPException(
            status_code=409, detail=tr("There's an automatic collection with that name already.")
        )
    now = int(time.time())
    row = CollectionRule(
        name=body.name.strip(),
        description=body.description.strip(),
        kind=body.kind,
        rule=json.dumps(body.rule),
        library_ids=json.dumps(body.library_ids),
        created_by=admin.username,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    result = _run_rules(request, db, only=row.id, quiet=True)
    db.refresh(row)
    # Reviewed (CodeQL stack-trace-exposure): as in get_rules, the rule's problem is one of
    # Bookend's own sentences.
    # codeql[py/stack-trace-exposure]
    return {**collections.rule_out(row), "ran": result}


@router.patch("/admin/collection-rules/{rule_id}")
def change_rule(
    rule_id: RowId,
    body: RuleChange,
    request: Request,
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    row = _rule(db, rule_id)
    if body.rule is not None:
        _check(row.kind, body.rule)
        row.rule = json.dumps(body.rule)
    if body.name is not None:
        taken = db.scalar(
            select(CollectionRule).where(
                func.lower(CollectionRule.name) == body.name.strip().lower(), CollectionRule.id != row.id
            )
        )
        if taken:
            raise HTTPException(
                status_code=409, detail=tr("There's an automatic collection with that name already.")
            )
        row.name = body.name.strip()
    if body.description is not None:
        row.description = body.description.strip()
    if body.library_ids is not None:
        row.library_ids = json.dumps(body.library_ids)
    row.updated_at = int(time.time())
    db.commit()
    result = _run_rules(request, db, only=row.id, quiet=True)
    db.refresh(row)
    # Reviewed (CodeQL stack-trace-exposure): as above.
    # codeql[py/stack-trace-exposure]
    return {**collections.rule_out(row), "ran": result}


@router.post("/admin/collection-rules/run")
def run_rules(
    request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    # Reviewed (CodeQL stack-trace-exposure): as above.
    # codeql[py/stack-trace-exposure]
    return _run_rules(request, db)


@router.post("/admin/collection-rules/{rule_id}/run")
def run_rule(
    rule_id: RowId, request: Request, _: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    _rule(db, rule_id)
    # Reviewed (CodeQL stack-trace-exposure): as above.
    # codeql[py/stack-trace-exposure]
    return _run_rules(request, db, only=rule_id)


@router.delete("/admin/collection-rules/{rule_id}")
def delete_rule(
    rule_id: RowId,
    request: Request,
    keep: bool = Query(False),
    row: SignIn = Depends(current_sign_in),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    """Stop an automatic collection; its collections go too unless `keep`
    (then they stay as ordinary shared collections)."""
    rule = _rule(db, rule_id)
    if keep:
        collections.drop_rule(None, db, rule, keep=True)
    else:
        as_this_person(request, db, row, lambda abs_: collections.drop_rule(abs_, db, rule, keep=False))
    return {"ok": True}


# --- comics: Kavita's collections ----------------------------------------------------


def _series_id(s: dict):
    return s.get("id", s.get("seriesId"))


def _seen_series(kavita, person: limits.Limits, cid: int) -> tuple[list, int]:
    """The ids of a Kavita collection's series that they may read, and how
    many it has in all."""
    every = [i for i in (_series_id(s) for s in kavita.collection_series(cid)) if i is not None]
    return [i for i in every if person.comic(i)], len(every)


@router.get("/comics/collections")
def get_comic_collections(
    request: Request, account: Account = Depends(comics_reader), db: Session = Depends(get_session)
) -> list[dict]:
    person = limits.limits_for(db, account)

    def run(kavita):
        found = [c for c in kavita.collections() if isinstance(c.get("id"), int)]
        # Someone with a highest age rating sees only the collections with a
        # series they may read, counted and pictured by those alone (a
        # collection's own picture is made from all its series).
        seen = {c["id"]: _seen_series(kavita, person, c["id"]) for c in found} if person.rated else {}
        return found, seen

    found, seen = with_kavita(request, db, run)
    out = []
    for c in found:
        count, cover = c.get("itemCount"), f"/api/comics/collections/{c['id']}/cover"
        if person.rated:
            ids, every = seen[c["id"]]
            if not ids:
                continue
            count = len(ids)
            if len(ids) < every:
                cover = f"/api/comics/series/{ids[0]}/cover"
        out.append(
            {
                "id": str(c["id"]),
                "name": c.get("title") or c.get("name") or "Collection",
                "description": c.get("summary") or "",
                "count": count,
                "cover": cover,
                "kind": "comics",
            }
        )
    return out


@router.get("/comics/collections/{cid}")
def get_comic_collection(
    cid: KavitaId,
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> dict:
    def run(kavita):
        about = next((c for c in kavita.collections() if c.get("id") == cid), None)
        if about is None:
            raise HTTPException(status_code=404, detail=tr("That collection isn't in Kavita any more."))
        series = kavita.collection_series(cid)
        return about, series

    about, series = with_kavita(request, db, run)
    person = limits.limits_for(db, account)
    every = len(series)
    series = [s for s in series if person.comic(s.get("id", s.get("seriesId")))]
    if every and not series:  # all of it is hidden from them: as if it weren't there
        raise HTTPException(status_code=404, detail=tr("That collection isn't in Kavita any more."))
    items = [
        {
            "id": str(s.get("id", s.get("seriesId"))),
            "kind": "comic",
            "source": "kavita",
            "library_id": str(s.get("libraryId") or ""),
            "library": s.get("libraryName"),
            "title": s.get("localizedName") or s.get("name") or "Untitled",
            "author": None,
            "cover": f"/api/comics/series/{s.get('id', s.get('seriesId'))}/cover",
            "formats": ["comic"],
            "has_audio": False,
            "ebook_format": None,
            "progress": None,
        }
        for s in series
        if s.get("id", s.get("seriesId")) is not None
    ]
    return {
        "id": str(cid),
        "name": about.get("title") or about.get("name") or "Collection",
        "description": about.get("summary") or "",
        "count": len(items),
        "kind": "comics",
        "items": items,
    }


@router.get("/comics/collections/{cid}/cover")
def get_comic_collection_cover(
    cid: KavitaId,
    request: Request,
    account: Account = Depends(comics_reader),
    db: Session = Depends(get_session),
) -> Response:
    person = limits.limits_for(db, account)

    def run(kavita):
        if person.rated:
            ids, every = _seen_series(kavita, person, cid)
            if not ids:
                raise HTTPException(status_code=404, detail=tr("That collection isn't in Kavita any more."))
            if len(ids) < every:  # its own picture would show the others
                return kavita.picture("/api/Image/series-cover", seriesId=ids[0])
        return kavita.picture("/api/Image/collection-cover", collectionTagId=cid)

    content, kind = with_kavita(request, db, run)
    return Response(content, media_type=kind, headers={"Cache-Control": PICTURE_CACHE})
