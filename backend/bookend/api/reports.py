"""Reports: anyone can tell the admins a book's cover or details are wrong
or missing; admins see the open ones on the Reports page and mark them fixed
or done. The person who reported sees where it stands on the book's page."""

from __future__ import annotations

import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import current_sign_in, require_admin
from ..db import get_session
from ..models import Account, Report, SignIn
from ..services import limits
from ..words import keep, tr
from .bounds import RowId
from .common import as_this_person

router = APIRouter(tags=["reports"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
KINDS = {
    "missing_cover": keep("Missing cover"),
    "wrong_cover": keep("Wrong cover"),
    "wrong_details": keep("Wrong details"),
    "other": keep("Something else"),
}
Kind = Literal["missing_cover", "wrong_cover", "wrong_details", "other"]
# One person can't flood the list: open reports at a time.
MAX_OPEN = 50


class NewReport(BaseModel):
    kind: Kind
    note: str = Field("", max_length=1000)


class ReportChange(BaseModel):
    status: Literal["open", "fixed", "done"]


def report_out(r: Report, *, who: str | None = None) -> dict:
    out = {
        "id": r.id,
        "item_id": r.item_id,
        "title": r.title,
        "kind": r.kind,
        "kind_label": tr(KINDS[r.kind]) if r.kind in KINDS else r.kind,
        "note": r.note,
        "status": r.status,
        "created_at": r.created_at,
        "updated_at": r.updated_at,
    }
    if who is not None:
        out["who"] = who
    return out


@router.post("/items/{item_id}/reports")
def make_report(
    item_id: Id,
    body: NewReport,
    request: Request,
    row: SignIn = Depends(current_sign_in),
    db: Session = Depends(get_session),
) -> dict:
    """Report a problem with a book. Reporting the same kind again while the
    first is still open adds to it instead of making another."""

    # The book must be one this person can see (and its title is kept).
    def read(abs_):
        limits.require_seen(abs_, item_id)  # and its title is kept and shown back
        return abs_.get(f"/api/items/{item_id}") or {}

    data = as_this_person(request, db, row, read)
    title = ((data.get("media") or {}).get("metadata") or {}).get("title") or "Untitled"
    note = body.note.strip()
    now = int(time.time())
    open_one = db.scalar(
        select(Report).where(
            Report.account_id == row.account_id,
            Report.item_id == item_id,
            Report.kind == body.kind,
            Report.status == "open",
        )
    )
    if open_one is not None:
        if note and note not in open_one.note:
            open_one.note = f"{open_one.note}\n{note}".strip()[:2000]
        open_one.updated_at = now
        db.commit()
        return report_out(open_one)
    count = db.scalar(
        select(func.count(Report.id)).where(Report.account_id == row.account_id, Report.status == "open")
    )
    if (count or 0) >= MAX_OPEN:
        raise HTTPException(
            status_code=429, detail=tr("You have a lot of open reports. Please wait for those first.")
        )
    r = Report(
        account_id=row.account_id,
        item_id=item_id,
        title=title[:300],
        kind=body.kind,
        note=note,
        status="open",
        created_at=now,
        updated_at=now,
    )
    db.add(r)
    db.commit()
    return report_out(r)


@router.get("/items/{item_id}/reports")
def my_reports(
    item_id: Id, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> list[dict]:
    """This person's reports about this book, newest first."""
    rows = db.scalars(
        select(Report)
        .where(Report.account_id == row.account_id, Report.item_id == item_id)
        .order_by(Report.created_at.desc(), Report.id.desc())
    )
    return [report_out(r) for r in rows]


@router.get("/admin/reports")
def all_reports(
    show: Literal["open", "all"] = Query("open"),
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    q = select(Report, Account.username).join(Account, Account.id == Report.account_id)
    if show == "open":
        q = q.where(Report.status == "open")
    rows = db.execute(q.order_by(Report.created_at.desc(), Report.id.desc()).limit(500)).all()
    open_count = db.scalar(select(func.count(Report.id)).where(Report.status == "open")) or 0
    return {"open": open_count, "items": [report_out(r, who=name) for r, name in rows]}


@router.get("/admin/reports/count")
def open_count(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return {"open": db.scalar(select(func.count(Report.id)).where(Report.status == "open")) or 0}


@router.patch("/admin/reports/{report_id}")
def change_report(
    report_id: RowId,
    body: ReportChange,
    _: Account = Depends(require_admin),
    db: Session = Depends(get_session),
) -> dict:
    r = db.get(Report, report_id)
    if r is None:
        raise HTTPException(status_code=404, detail=tr("That report isn't there any more."))
    r.status = body.status
    r.updated_at = int(time.time())
    db.commit()
    return report_out(r)
