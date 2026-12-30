"""The "Copy diagnostics" report (services/diagnostics.py, STUDIO-GAPS gap 7):
how the server is doing, for a problem report, with no names, addresses, keys
or file paths. Made-up people and values only."""

from __future__ import annotations

import logging
import time

from bookend.config import settings
from bookend.db import SessionLocal
from bookend.models import Account, Connection, Setting
from bookend.services import diagnostics

KAVITA_KEY = "kavita-key-0123456789abcdef0123"
MAIL_PASSWORD = "mail-pass-xyz"


def test_scrub_takes_out_addresses_paths_and_keys():
    s = diagnostics.scrub
    assert (
        s("Couldn't reach http://192.168.1.20:13378/api?x=1 in time", []) == "Couldn't reach [link] in time"
    )
    assert s("from 10.0.0.7", []) == "from [address]"
    assert s("from fe80::1c2:3ff and 2001:db8:0:0:0:0:2:1", []) == "from [address] and [address]"
    assert s("at 12:34:56 it stopped", []) == "at 12:34:56 it stopped"
    assert s("mail reader@example.org", []) == "mail [email]"
    home = "C:" + "\\" + "Users"
    assert s("can't open " + home + r"\Someone\bookend\bookend.db", []) == "can't open [path]"
    assert s(r"can't open \\nas\share\file", []) == "can't open [path]"
    assert s("bad /volume1/Audio Books/Lantern Tide/01.m4b here", []) == "bad [path] here"
    assert s("host nas.local and media.example.com", []) == "host [address] and [address]"
    assert s("token=abc123 and Bearer abcdefgh12345678", []) == "token=*** and Bearer ***"
    assert s("got 3f9a8c7d6e5b4a39281706f5e4d3c2b1a0 back", []) == "got [key] back"
    assert s("key eyJhbGciOiJIUzI1NiJ9.eyJ1c2VySWQiOiJ4In0.c2ln said no", []) == "key [key] said no"
    assert s("Robin's request failed", ["Robin"]) == "[private]'s request failed"
    assert s("Robinson stays", ["Robin"]) == "Robinson stays"
    assert s("file cover.jpg.bak and book.epub stay", []) == "file cover.jpg.bak and book.epub stay"
    assert s(None, []) == ""


def test_a_very_long_line_is_cut_before_the_patterns_run():
    # Some patterns take time that grows with the square of a line's length on odd text like
    # this (about 2.7 s for 8,000 letters here, minutes for 100,000). Cut first, it's quick.
    start = time.perf_counter()
    out = diagnostics.scrub("a." * 50_000, [])
    assert time.perf_counter() - start < 1.0
    assert len(out) <= diagnostics.LINE_MAX


def test_the_cut_drops_the_word_it_goes_through():
    cut = diagnostics._cut
    assert cut("short", 10) == "short"
    assert cut("aa bb cc", 5) == "aa bb"
    assert cut("aa bbbb cc", 5) == "aa"
    assert cut("aaaaaaa", 3) == ""
    # Half a key at the cut would be too short to look like one. Here what comes before it
    # shrinks to under LINE_MAX letters, so the half would show if it were kept.
    name = "p" * 100
    head = " ".join([name] * 19) + " " + "q" * 70 + " "
    assert len(head) == 1990
    out = diagnostics.scrub(head + "Zx9" * 10 + " the end", [name])
    assert out == "[private] " * 19 + "q" * 70


def test_the_report_leaves_out_what_is_private(client, root, kid, monkeypatch):
    # client: the app running, so its log buffer takes the warnings below.
    monkeypatch.setattr(settings, "kavita_url", "http://kavita.home.test:5000")
    with SessionLocal() as db:
        db.query(Account).filter_by(username="kid").one().kindle_email = "kid_reads@kindle.com"
        db.merge(Connection(kind="kavita", key=KAVITA_KEY, ok=True, saved_by="Robin"))
        db.merge(Setting(key="move_over.booklore_address", value="http://booklore.home.test:6060"))
        db.merge(Setting(key="mail_smtp_password", value=MAIL_PASSWORD))
        db.merge(Setting(key="mail_smtp_username", value="family-mail@example.org"))
        db.commit()
    log = logging.getLogger("bookend.test")
    log.warning("kid couldn't open %s from 192.168.1.50", settings.data_dir / "bookend.db")
    log.warning("Kavita at kavita.home.test:5000 turned down %s", KAVITA_KEY)
    # Reviewed (CodeQL clear-text-logging-sensitive-data): on purpose. The test logs a made-up
    # password into the test's own log so it can prove the diagnostics hide it.
    # codeql[py/clear-text-logging-sensitive-data]
    log.warning("mail as family-mail@example.org with %s failed for kid_reads@kindle.com", MAIL_PASSWORD)
    log.warning("BookLore at booklore.home.test:6060 said no")

    r = root.get("/api/system/diagnostics")
    assert r.status_code == 200, r.text
    text = r.json()["text"]
    assert text.startswith("Bookend diagnostics, made ")
    assert "Version: " in text and "(database schema " in text
    assert "Counts: 2 people (1 admin), 2 signed-in devices" in text
    assert "Checks:\n  OK: Database\n  OK: Audiobookshelf: version " in text
    assert "  Not set up: Bindarr" in text
    assert "WARNING bookend.test: [private] couldn't open [private] from [address]" in text
    for secret in (
        "Robin",
        "kid_reads",
        "kindle.com",
        KAVITA_KEY,
        MAIL_PASSWORD,
        "family-mail",
        "kavita.home.test",
        "booklore.home.test",
        "192.168.1.50",
        str(settings.data_dir),
        "bookend.db",
    ):
        assert secret not in text, secret
    # Only our own words and the placeholders: nobody's name, anywhere.
    assert " kid " not in text and "kid's" not in text


def test_only_admins_can_have_it(kid, client):
    assert kid.get("/api/system/diagnostics").status_code == 403
    assert client.get("/api/system/diagnostics").status_code == 401
