"""Send to Kindle's server side: the mail account (admins, on Connections),
each person's Kindle address (My account) and sending a book."""

from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import current_account, current_sign_in, require_admin
from ..db import get_session
from ..models import Account, SignIn
from ..services import kindle, limits, mail_providers
from ..words import keep, tr, tr_n
from .common import as_this_person

log = logging.getLogger(__name__)

router = APIRouter(tags=["kindle"])

Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]

NOT_ALLOWED = keep(
    "Sending books is turned off for your account (it goes with saving books to a phone). "
    "Ask whoever runs Bookend."
)


# --- the mail account (admins) ----------------------------------------------------------


class MailSettings(BaseModel):
    # One of mail_providers.PROVIDERS; its server, port and security win
    # over the fields below, which only "other" uses.
    smtp_provider: str = Field(max_length=32)
    smtp_host: str | None = Field(default=None, max_length=255)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl", "none"] | None = None
    smtp_username: str | None = Field(default=None, max_length=255)
    # None keeps the saved one; an empty string removes it.
    smtp_password: str | None = Field(default=None, max_length=500)
    smtp_from: str | None = Field(default=None, max_length=255)
    smtp_from_name: str | None = Field(default=None, max_length=100)


def _clean(value: str | None) -> str | None:
    return (value or "").strip() or None


@router.get("/admin/mail")
def read_mail_settings(_: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    return kindle.public_settings(db)


@router.put("/admin/mail")
def save_mail_settings(
    body: MailSettings, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    provider = mail_providers.get(body.smtp_provider)
    if provider is None:
        raise HTTPException(status_code=422, detail=tr("Pick a mail provider from the list."))
    if not mail_providers.works(provider):
        raise HTTPException(status_code=422, detail=tr(provider["help"]))
    sender = _clean(body.smtp_from)
    if not sender:
        raise HTTPException(status_code=422, detail=tr("Add the address emails are sent from."))
    if not kindle.email_ok(sender):
        raise HTTPException(
            status_code=422, detail=tr("The sending address doesn't look like an email address.")
        )
    values = {
        "smtp_provider": provider["id"],
        "smtp_from": sender,
        "smtp_from_name": " ".join((body.smtp_from_name or "").split()) or None,
        "smtp_password": body.smtp_password,
    }
    if provider["id"] == "other":
        host = _clean(body.smtp_host)
        if not host:
            raise HTTPException(
                status_code=422, detail=tr("Add the mail server's name, like smtp.example.com.")
            )
        values |= {
            "smtp_host": host,
            "smtp_port": body.smtp_port or 587,
            "smtp_security": body.smtp_security or "starttls",
            "smtp_username": _clean(body.smtp_username),
        }
    else:
        rule = provider["username"]
        username = sender if rule == "address" else rule or _clean(body.smtp_username)
        if not username:
            raise HTTPException(
                status_code=422, detail=tr("Add the SMTP login {name} shows you.", name=tr(provider["name"]))
            )
        values |= {
            "smtp_host": provider["host"],
            "smtp_port": provider["port"],
            "smtp_security": provider["security"],
            "smtp_username": username,
        }
    saved = kindle.get_settings(db)
    keeps_password = body.smtp_password is None and bool(saved.get("smtp_password"))
    if keeps_password and any(
        values[k] != saved.get(k) for k in ("smtp_host", "smtp_port", "smtp_security", "smtp_username")
    ):
        raise HTTPException(
            status_code=422,
            detail=tr(
                "Type the password again: the mail server or login changed, and the saved password "
                "only goes to the server it was typed for."
            ),
        )
    if values["smtp_security"] == "none" and (keeps_password or body.smtp_password):
        raise HTTPException(
            status_code=422,
            detail=tr("Pick STARTTLS or SSL when there's a password, so it isn't sent in the clear."),
        )
    kindle.save_settings(db, values)
    log.info("Mail settings changed by %s (%s)", admin.username, provider["id"])
    return kindle.public_settings(db)


@router.delete("/admin/mail")
def forget_mail_settings(admin: Account = Depends(require_admin), db: Session = Depends(get_session)) -> dict:
    """Stop sending to Kindles: forget the mail account (and its password)."""
    kindle.save_settings(db, dict.fromkeys(kindle.SETTINGS, ""))
    log.info("Mail settings removed by %s", admin.username)
    return kindle.public_settings(db)


class TestMail(BaseModel):
    to: str = Field(max_length=255)


@router.post("/admin/mail/test")
def send_test_mail(
    body: TestMail, admin: Account = Depends(require_admin), db: Session = Depends(get_session)
) -> dict:
    """Send a test email now, to an ordinary address (a Kindle address would
    turn down an email with no book). Answers in plain words when it fails."""
    to = body.to.strip()
    if not kindle.email_ok(to):
        raise HTTPException(status_code=422, detail=tr("That doesn't look like an email address."))
    s = kindle.get_settings(db)
    text = tr("If you can read this, Bookend can send books to Kindles from this address.")
    try:
        kindle.send(s, kindle.message(s, to, tr("Bookend: test email"), text, None))
    except kindle.MailError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None
    log.info("Test email sent by %s", admin.username)
    return {"sent": True}


# --- each person's Kindle address --------------------------------------------------------


def _kindle_out(account: Account, db: Session) -> dict:
    s = kindle.get_settings(db)
    return {
        "address": account.kindle_email,
        # Set up on this server, and who the books come from (to approve on Amazon).
        "ready": kindle.mail_ready(s),
        "sender": s.get("smtp_from") if kindle.mail_ready(s) else None,
        "allowed": account.can_download,
        "formats": sorted(kindle.FORMATS),
        "max_mb": kindle.MAX_BYTES // (1024 * 1024),
        "amazon_settings": kindle.AMAZON_SETTINGS,
    }


@router.get("/me/kindle")
def read_kindle(account: Account = Depends(current_account), db: Session = Depends(get_session)) -> dict:
    """The person's Kindle address, and whether Send to Kindle is set up."""
    return _kindle_out(account, db)


class KindleAddress(BaseModel):
    # An empty string removes it.
    address: str = Field(max_length=255)


@router.put("/me/kindle")
def save_kindle(
    body: KindleAddress, account: Account = Depends(current_account), db: Session = Depends(get_session)
) -> dict:
    address = body.address.strip().lower()
    if address:
        problem = kindle.kindle_address_problem(address)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    account.kindle_email = address or None
    db.commit()
    return _kindle_out(account, db)


@router.post("/items/{item_id}/send-to-kindle")
def send_to_kindle(
    item_id: Id, request: Request, row: SignIn = Depends(current_sign_in), db: Session = Depends(get_session)
) -> dict:
    """Email the book's EPUB or PDF to the person's Kindle address."""
    account = row.account
    if not account.can_download:
        raise HTTPException(status_code=403, detail=tr(NOT_ALLOWED))
    s = kindle.get_settings(db)
    if not kindle.mail_ready(s):
        raise HTTPException(
            status_code=409,
            detail=tr("Send to Kindle isn't set up on this server yet. Ask whoever runs Bookend."),
        )
    to = account.kindle_email
    if not to:
        # The apps link to My account on this code, whatever the language.
        raise HTTPException(
            status_code=409,
            detail=tr("Add your Kindle address on My account first."),
            headers={"X-Bookend-Problem": "kindle-address"},
        )
    limit: kindle.SendLimit = request.app.state.kindle_limit
    wait = limit.take(account.id)
    if wait:
        minutes = max(1, (wait + 59) // 60)
        raise HTTPException(
            status_code=429,
            detail=tr_n(
                minutes,
                "That's a lot of books in an hour. Try again in {n} minute.",
                "That's a lot of books in an hour. Try again in {n} minutes.",
            ),
            headers={"Retry-After": str(wait)},
        )
    try:
        book = as_this_person(request, db, row, lambda abs_: _fetch(abs_, item_id))
        msg = kindle.message(
            s,
            to,
            book["title"],
            tr("{title}, sent from Bookend.", title=book["title"]),
            (kindle.file_name(book["title"], book["format"]), book["data"], kindle.FORMATS[book["format"]]),
        )
        kindle.send(s, msg)
    except HTTPException:
        limit.give_back(account.id)
        raise
    except kindle.MailError as e:
        limit.give_back(account.id)
        log.warning("Send to Kindle failed for %s (item %s): %s", account.username, item_id, e)
        raise HTTPException(status_code=502, detail=str(e)) from None
    log.info(
        "%s sent item %s to their Kindle (%s, %d KB)",
        account.username,
        item_id,
        kindle.mask(to),
        len(book["data"]) // 1024,
    )
    return {"sent": True, "to": to}


def _fetch(abs_, item_id: str) -> dict:
    """The book's details and its ebook file, as this person may see them."""
    limits.require(abs_, item_id, "ebooks")
    item = abs_.get(f"/api/items/{item_id}") or {}
    book = kindle.kindle_book(item)
    if book["problem"]:
        raise HTTPException(status_code=422, detail=book["problem"])
    data, _ = abs_.get_bytes(f"/api/items/{item_id}/ebook", timeout=120.0)
    if len(data) > kindle.MAX_BYTES:
        raise HTTPException(
            status_code=422,
            detail=tr(
                "This ebook is {size} MB, and Kindle's email service takes up to 50 MB.",
                size=f"{len(data) / (1024 * 1024):.0f}",
            ),
        )
    return {**book, "data": data}
