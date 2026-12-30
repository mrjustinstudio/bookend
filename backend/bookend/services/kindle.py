"""Send to Kindle: email a book's EPUB or PDF to the person's own Kindle.

- Whoever runs Bookend sets up the mail account on the Connections page
  (any SMTP account; mail_providers fills in the server for common ones).
  The password is never sent back to the browser.
- Each person saves their Send-to-Kindle address on My account. Only
  Amazon's own Kindle addresses are taken, so Bookend can't be used to mail
  books to anyone else.
- Amazon's email route takes EPUB and PDF (among others; not MOBI or AZW3)
  up to 50 MB in all, and only from senders the person approved on Amazon.
  It doesn't send reading progress back, so there's nothing to sync.
"""

from __future__ import annotations

import re
import smtplib
import socket
import ssl
import threading
import time
from collections import defaultdict, deque
from email.message import EmailMessage
from email.utils import formataddr

from sqlalchemy.orm import Session

from ..models import Setting
from ..words import tr
from . import mail_providers

SETTINGS = (
    "smtp_provider",
    "smtp_host",
    "smtp_port",
    "smtp_security",
    "smtp_username",
    "smtp_password",
    "smtp_from",
    "smtp_from_name",
)
SECRETS = ("smtp_password",)
SECURITY = ("starttls", "ssl", "none")
# Up to 64 letters before the @, then names with one dot between each: no two
# parts can take the same letters, so checking a long string stays quick.
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s.]{1,63}(?:\.[^@\s.]{1,63})+$")
# Amazon's Send-to-Kindle addresses: name@kindle.com, or name@free.kindle.com
# (delivered over Wi-Fi only).
KINDLE_DOMAINS = ("kindle.com", "free.kindle.com")
KINDLE_ADDRESS = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@(?:free\.)?kindle\.com$")

# What Amazon's email route takes that ABS keeps as an ebook, and its type.
FORMATS = {"epub": "application/epub+zip", "pdf": "application/pdf"}
MAX_BYTES = 50 * 1024 * 1024  # Amazon: 50 MB in all per email
SENDS_PER_HOUR = 20  # per person, so one account can't flood the mail server
TIMEOUT = 60  # seconds for the mail server; a big book takes a while to upload
# Amazon's Manage Your Content and Devices, where the approved-sender list lives.
AMAZON_SETTINGS = "https://www.amazon.com/mycd"

# Tests swap in a fake mail server.
SMTP = smtplib.SMTP
SMTP_SSL = smtplib.SMTP_SSL


class MailError(Exception):
    """Sending didn't work; the message says why in plain words."""


# --- the mail account --------------------------------------------------------------


def _key(name: str) -> str:
    return f"mail_{name}"


def get_settings(db: Session) -> dict:
    out: dict = {}
    for name in SETTINGS:
        row = db.get(Setting, _key(name))
        out[name] = row.value if row and row.value != "" else None
    try:
        out["smtp_port"] = int(out["smtp_port"]) if out["smtp_port"] else 587
    except ValueError:
        out["smtp_port"] = 587
    out["smtp_security"] = out["smtp_security"] if out["smtp_security"] in SECURITY else "starttls"
    return out


def public_settings(db: Session) -> dict:
    """The mail account for the Connections page: never the password itself."""
    s = get_settings(db)
    ready = mail_ready(s)
    for name in SECRETS:
        s[f"{name}_set"] = bool(s.pop(name))
    s["ready"] = ready
    s["providers"] = mail_providers.shown()
    return s


def save_settings(db: Session, values: dict) -> None:
    """Save the settings given. A secret left as None keeps the saved one;
    an empty string removes it."""
    for name, value in values.items():
        if name not in SETTINGS:
            continue
        if name in SECRETS and value is None:
            continue
        text = "" if value is None else str(value)
        db.merge(Setting(key=_key(name), value=text))
    db.commit()


def mail_ready(s: dict) -> bool:
    return bool(s.get("smtp_host") and s.get("smtp_from"))


def email_ok(address: str | None) -> bool:
    # The length first, so the pattern never sees a long string.
    return bool(address and len(address) <= 255 and EMAIL.match(address))


def kindle_address_problem(address: str) -> str | None:
    """Why ``address`` can't be a Kindle address, or None when it's fine."""
    if not KINDLE_ADDRESS.match(address):
        return tr("Use your Send-to-Kindle address, the one that ends in @kindle.com.")
    return None


def mask(address: str) -> str:
    """name@kindle.com as n…e@kindle.com, for logs."""
    name, _, domain = address.partition("@")
    return f"{name[:1]}…{name[-1:]}@{domain}" if len(name) > 2 else f"…@{domain}"


# --- sending -------------------------------------------------------------------------


def _one_line(text: str) -> str:
    return " ".join((text or "").split())


def file_name(title: str, fmt: str) -> str:
    """A safe file name for the attachment: Amazon shows the book's own title,
    but some mail servers turn down odd names."""
    clean = re.sub(r"[^\w .,'()&!-]+", "", title, flags=re.UNICODE)
    clean = " ".join(clean.split())[:120].strip(" .") or "Book"
    return f"{clean}.{fmt}"


def message(
    s: dict, to: str, subject: str, text: str, attachment: tuple[str, bytes, str] | None
) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((s.get("smtp_from_name") or "Bookend", s["smtp_from"]))
    msg["To"] = to
    msg["Subject"] = _one_line(subject)[:200]
    msg.set_content(text)
    if attachment:
        name, data, kind = attachment
        maintype, _, subtype = kind.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg


def send(s: dict, msg: EmailMessage) -> None:
    """Send one email, or raise MailError saying in plain words what went
    wrong."""
    if not mail_ready(s):
        raise MailError(tr("Send to Kindle isn't set up on this server yet (Connections, Email)."))
    host, port = s["smtp_host"], s["smtp_port"]
    context = ssl.create_default_context()
    try:
        if s["smtp_security"] == "ssl":
            server = SMTP_SSL(host, port, timeout=TIMEOUT, context=context)
        else:
            server = SMTP(host, port, timeout=TIMEOUT)
        with server:
            if s["smtp_security"] == "starttls":
                server.starttls(context=context)
            if s.get("smtp_username"):
                server.login(s["smtp_username"], s.get("smtp_password") or "")
            server.ehlo_or_helo_if_needed()
            limit = server.esmtp_features.get("size", "") if server.does_esmtp else ""
            if limit.isdigit() and int(limit) and len(msg.as_bytes()) > int(limit):
                raise MailError(
                    tr(
                        "The book is too big for this mail account: it takes emails up to about "
                        "{size} MB, and attached files grow by about a third "
                        "when they're emailed.",
                        size=int(limit) // (1024 * 1024),
                    )
                )
            server.send_message(msg)
    except MailError:
        raise
    except smtplib.SMTPAuthenticationError as e:
        raise MailError(
            tr(
                "The mail server turned down the user name or password. Gmail, iCloud and Yahoo need an app "
                "password, not your normal one."
            )
        ) from e
    except smtplib.SMTPSenderRefused as e:
        if e.smtp_code == 552:
            raise MailError(tr("The mail server said the email is too big.")) from e
        raise MailError(
            tr(
                "The mail server won't send from {address}. Use the account's own address or a sender "
                "you verified with the provider.",
                address=s["smtp_from"],
            )
        ) from e
    except smtplib.SMTPRecipientsRefused as e:
        raise MailError(tr("The mail server turned down the address it was sent to.")) from e
    except smtplib.SMTPDataError as e:
        if e.smtp_code == 552:
            raise MailError(tr("The mail server said the email is too big.")) from e
        raise MailError(tr("The mail server didn't take the email ({code}).", code=e.smtp_code)) from e
    except smtplib.SMTPNotSupportedError as e:
        raise MailError(
            tr("That mail server doesn't offer STARTTLS on this port. Try SSL on port 465.")
        ) from e
    except ssl.SSLError as e:
        raise MailError(
            tr(
                "The secure connection didn't work. Check the port and security: 587 is usually STARTTLS, "
                "465 is SSL."
            )
        ) from e
    except socket.gaierror as e:
        raise MailError(tr("Can't find the mail server {host}. Check its name.", host=host)) from e
    except (TimeoutError, ConnectionError, smtplib.SMTPServerDisconnected) as e:
        raise MailError(
            tr(
                "Can't reach {host} on port {port}, or it hung up. Check the port and security.",
                host=host,
                port=port,
            )
        ) from e
    except (smtplib.SMTPException, OSError) as e:
        raise MailError(tr("Couldn't send the email ({error}).", error=e.__class__.__name__)) from e


# --- how often one person may send -----------------------------------------------------


class SendLimit:
    """At most ``per_hour`` sends an hour for each person."""

    def __init__(self, per_hour: int = SENDS_PER_HOUR):
        self.per_hour = per_hour
        self._sent: dict[int, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def take(self, account_id: int, now: float | None = None) -> int:
        """Count a send, or return the seconds to wait when there have been
        too many (0 means go ahead)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            sent = self._sent[account_id]
            while sent and now - sent[0] >= 3600:
                sent.popleft()
            if len(sent) >= self.per_hour:
                return int(3600 - (now - sent[0])) + 1
            sent.append(now)
            return 0

    def give_back(self, account_id: int) -> None:
        """A send that didn't go out doesn't count."""
        with self._lock:
            if self._sent[account_id]:
                self._sent[account_id].pop()


def kindle_book(item: dict) -> dict:
    """What Send to Kindle needs to know about a book: its title, its ebook's
    format and size, and why it can't go (None when it can)."""
    media = item.get("media") or {}
    title = (media.get("metadata") or {}).get("title") or "Book"
    ebook = media.get("ebookFile") if isinstance(media.get("ebookFile"), dict) else None
    fmt = (ebook or {}).get("ebookFormat")
    size = ((ebook or {}).get("metadata") or {}).get("size")
    problem = None
    if not ebook:
        problem = tr("This book has no ebook to send.")
    elif fmt not in FORMATS:
        problem = tr(
            "Kindle's email service doesn't take {format} files, only EPUB and PDF "
            "(among Bookend's ebook formats).",
            format=str(fmt or "these").upper(),
        )
    elif isinstance(size, int) and size > MAX_BYTES:
        problem = tr(
            "This ebook is {size} MB, and Kindle's email service takes up to 50 MB.",
            size=f"{size / (1024 * 1024):.0f}",
        )
    return {"title": title, "format": fmt, "size": size, "problem": problem}
