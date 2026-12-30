"""Send to Kindle: the mail account, each person's Kindle address, sending."""

import smtplib

import pytest

from bookend.services import kindle

from .conftest import KID, sign_in
from .fake_library import EBOOK_BYTES, PHM, RAMA, RAMA2

GMAIL = {"smtp_provider": "gmail", "smtp_from": "books@example.com", "smtp_password": "abcd efgh ijkl mnop"}


class FakeMail:
    """A mail server that keeps what it's given."""

    def __init__(self):
        self.sent = []
        self.connections = []
        self.size = None  # what the server says it takes (its SIZE extension)
        self.refuse_login = False
        self.fail = None  # an error to raise when sending

    def plain(self, host, port, timeout=None):
        return FakeServer(self, host, port, ssl=False)

    def secure(self, host, port, timeout=None, context=None):
        return FakeServer(self, host, port, ssl=True)


class FakeServer:
    def __init__(self, box, host, port, ssl):
        self.box = box
        box.connections.append({"host": host, "port": port, "ssl": ssl, "tls": False, "login": None})
        self.does_esmtp = True
        self.esmtp_features = {"size": str(box.size)} if box.size else {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.box.connections[-1]["tls"] = True

    def login(self, user, password):
        if self.box.refuse_login:
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
        self.box.connections[-1]["login"] = (user, password)

    def ehlo_or_helo_if_needed(self):
        pass

    def send_message(self, msg):
        if self.box.fail:
            raise self.box.fail
        self.box.sent.append(msg)


@pytest.fixture
def mail(monkeypatch):
    box = FakeMail()
    monkeypatch.setattr(kindle, "SMTP", box.plain)
    monkeypatch.setattr(kindle, "SMTP_SSL", box.secure)
    return box


@pytest.fixture
def ready(root, mail):
    """Mail set up, and the root account's Kindle address saved."""
    assert root.put("/api/admin/mail", json=GMAIL).status_code == 200
    assert root.put("/api/me/kindle", json={"address": "reader_42@kindle.com"}).status_code == 200
    return mail


# --- the mail account ------------------------------------------------------------------


def test_admins_set_up_the_mail_account_and_never_see_the_password(root):
    r = root.put("/api/admin/mail", json=GMAIL)
    assert r.status_code == 200
    s = r.json()
    assert s["ready"] and s["smtp_password_set"]
    assert (s["smtp_host"], s["smtp_port"], s["smtp_security"]) == ("smtp.gmail.com", 587, "starttls")
    assert s["smtp_username"] == "books@example.com"
    assert "abcd" not in r.text
    assert "abcd" not in root.get("/api/admin/mail").text
    assert any(p["id"] == "resend" for p in s["providers"])


def test_only_admins_reach_the_mail_account(kid):
    assert kid.get("/api/admin/mail").status_code == 403
    assert kid.put("/api/admin/mail", json=GMAIL).status_code == 403
    assert kid.post("/api/admin/mail/test", json={"to": "me@example.com"}).status_code == 403


def test_the_saved_password_only_goes_to_the_server_it_was_typed_for(root):
    root.put("/api/admin/mail", json=GMAIL)
    # Same server, no password typed: the saved one is kept.
    assert (
        root.put(
            "/api/admin/mail", json={**GMAIL, "smtp_password": None, "smtp_from_name": "Books"}
        ).status_code
        == 200
    )
    other = {"smtp_provider": "other", "smtp_host": "mail.example.net", "smtp_from": "books@example.com"}
    r = root.put("/api/admin/mail", json=other)
    assert r.status_code == 422 and "Type the password again" in r.json()["detail"]
    r = root.put("/api/admin/mail", json={**other, "smtp_security": "none", "smtp_password": "secret"})
    assert r.status_code == 422 and "STARTTLS or SSL" in r.json()["detail"]


def test_outlook_and_bad_addresses_are_turned_down(root):
    r = root.put("/api/admin/mail", json={**GMAIL, "smtp_provider": "outlook"})
    assert r.status_code == 422 and "Microsoft" in r.json()["detail"]
    assert root.put("/api/admin/mail", json={**GMAIL, "smtp_from": "not an address"}).status_code == 422
    assert root.put("/api/admin/mail", json={**GMAIL, "smtp_provider": "nope"}).status_code == 422


def test_a_test_email_goes_out(root, mail):
    root.put("/api/admin/mail", json=GMAIL)
    r = root.post("/api/admin/mail/test", json={"to": "me@example.com"})
    assert r.json() == {"sent": True}
    (msg,) = mail.sent
    assert msg["To"] == "me@example.com" and "books@example.com" in msg["From"]
    assert mail.connections[0] == {
        "host": "smtp.gmail.com",
        "port": 587,
        "ssl": False,
        "tls": True,
        "login": ("books@example.com", "abcd efgh ijkl mnop"),
    }


def test_a_refused_password_is_explained(root, mail):
    root.put("/api/admin/mail", json=GMAIL)
    mail.refuse_login = True
    r = root.post("/api/admin/mail/test", json={"to": "me@example.com"})
    assert r.status_code == 502 and "app password" in r.json()["detail"]


def test_forgetting_the_mail_account(root):
    root.put("/api/admin/mail", json=GMAIL)
    s = root.delete("/api/admin/mail").json()
    assert not s["ready"] and not s["smtp_password_set"]


# --- the Kindle address ----------------------------------------------------------------


def test_people_save_their_own_kindle_address(root, kid):
    r = kid.put("/api/me/kindle", json={"address": "  Kid.Reader@Kindle.com "})
    assert r.status_code == 200
    assert r.json()["address"] == "kid.reader@kindle.com"
    assert kid.get("/api/me/kindle").json()["address"] == "kid.reader@kindle.com"
    assert root.get("/api/me/kindle").json()["address"] is None
    assert kid.put("/api/me/kindle", json={"address": "kid@free.kindle.com"}).status_code == 200
    assert kid.put("/api/me/kindle", json={"address": ""}).json()["address"] is None


def test_only_kindle_addresses_are_taken(root):
    for address in ("me@gmail.com", "me@kindle.com.evil.example", "me@notkindle.com", "a b@kindle.com"):
        r = root.put("/api/me/kindle", json={"address": address})
        assert r.status_code == 422, address
        assert "@kindle.com" in r.json()["detail"]


def test_the_account_page_learns_who_books_come_from(root):
    k = root.get("/api/me/kindle").json()
    assert not k["ready"] and k["sender"] is None
    assert k["formats"] == ["epub", "pdf"] and k["max_mb"] == 50
    root.put("/api/admin/mail", json=GMAIL)
    k = root.get("/api/me/kindle").json()
    assert k["ready"] and k["sender"] == "books@example.com" and k["allowed"]


# --- sending ---------------------------------------------------------------------------


def test_an_epub_goes_to_the_persons_kindle(root, ready):
    r = root.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 200, r.text
    assert r.json() == {"sent": True, "to": "reader_42@kindle.com"}
    (msg,) = ready.sent
    assert msg["To"] == "reader_42@kindle.com"
    assert "books@example.com" in msg["From"]
    (part,) = list(msg.iter_attachments())
    assert part.get_filename() == "Rendezvous with Rama.epub"
    assert part.get_content_type() == "application/epub+zip"
    assert part.get_content() == EBOOK_BYTES


def test_a_pdf_goes_too(root, ready):
    assert root.post(f"/api/items/{RAMA2}/send-to-kindle").status_code == 200
    (part,) = list(ready.sent[0].iter_attachments())
    assert part.get_filename() == "Rama II.pdf" and part.get_content_type() == "application/pdf"


def test_books_kindle_can_not_take(app, abs_server, root, ready):
    r = root.post(f"/api/items/{PHM}/send-to-kindle")
    assert r.status_code == 422 and "no ebook" in r.json()["detail"]
    abs_server.library.items[RAMA]["media"]["ebookFile"]["ebookFormat"] = "mobi"
    r = root.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 422 and "MOBI" in r.json()["detail"]
    abs_server.library.items[RAMA2]["media"]["ebookFile"]["metadata"]["size"] = 60 * 1024 * 1024
    r = root.post(f"/api/items/{RAMA2}/send-to-kindle")
    assert r.status_code == 422 and "50 MB" in r.json()["detail"]
    assert ready.sent == []


def test_nothing_goes_until_it_is_set_up(root, mail):
    r = root.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 409 and "isn't set up" in r.json()["detail"]
    assert "x-bookend-problem" not in r.headers
    root.put("/api/admin/mail", json=GMAIL)
    r = root.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 409 and "My account" in r.json()["detail"]
    # The apps show their My account link on this code, in any language.
    assert r.headers["x-bookend-problem"] == "kindle-address"
    assert mail.sent == []


def test_it_goes_with_the_saving_permission_and_library_access(app, abs_server, root, ready):
    kid = sign_in(app, KID)  # may not save books, and sees only the audiobooks
    kid.put("/api/me/kindle", json={"address": "kid@kindle.com"})
    r = kid.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 403 and "turned off" in r.json()["detail"]
    abs_server.can_download["u-kid"] = True
    kid = sign_in(app, KID)
    r = kid.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 403 and r.json()["detail"] == "Audiobookshelf doesn't let you see that."
    assert ready.sent == []


def test_a_mail_server_that_takes_less_says_so(root, ready):
    ready.size = 100  # bytes
    r = root.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 502 and "too big for this mail account" in r.json()["detail"]
    ready.size = None
    ready.fail = smtplib.SMTPDataError(552, b"Message size exceeds fixed limit")
    r = root.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 502 and "too big" in r.json()["detail"]


def test_one_person_can_not_flood_the_mail_server(app, root, ready):
    app.state.kindle_limit = kindle.SendLimit(per_hour=2)
    ready.fail = smtplib.SMTPServerDisconnected("gone")
    assert root.post(f"/api/items/{RAMA}/send-to-kindle").status_code == 502  # doesn't count
    ready.fail = None
    assert root.post(f"/api/items/{RAMA}/send-to-kindle").status_code == 200
    assert root.post(f"/api/items/{RAMA2}/send-to-kindle").status_code == 200
    r = root.post(f"/api/items/{RAMA}/send-to-kindle")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_the_send_limit_counts_an_hour():
    limit = kindle.SendLimit(per_hour=1)
    assert limit.take(1, now=0) == 0
    assert limit.take(1, now=10) == 3591
    assert limit.take(2, now=10) == 0
    assert limit.take(1, now=3600) == 0


def test_file_names_and_masked_addresses():
    assert kindle.file_name("Rendezvous / with: Rama?", "epub") == "Rendezvous with Rama.epub"
    assert kindle.file_name("...", "pdf") == "Book.pdf"
    assert kindle.mask("reader_42@kindle.com") == "r…2@kindle.com"


def test_signed_out_people_can_not_send(client):
    assert client.post(f"/api/items/{RAMA}/send-to-kindle").status_code == 401
    assert client.get("/api/me/kindle").status_code == 401
