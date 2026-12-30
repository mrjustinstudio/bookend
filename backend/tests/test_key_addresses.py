"""A saved key never follows a new address (security-and-quality-pass.md).

The Audiobookshelf admin, Kavita and Bindarr keys go to addresses the
server's settings give. Each is kept with the address it was checked against;
when that setting changes, Bookend sends the key nowhere and asks an admin to
enter it again. (Navidrome's password: test_hardening.py; the mail account's:
test_kindle.py.)"""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from bookend.config import settings
from bookend.db import SessionLocal
from bookend.models import Connection
from bookend.services import connections

from .fake_kavita import KEY as KAVITA_KEY

MOVED = (
    "{name}: saved for another address, so Bookend won't send it to {url}. "
    "An admin can enter it again under Admin, Connections."
)


def _saved_url(kind: str) -> str | None:
    with SessionLocal() as db:
        return db.get(Connection, kind).url


def test_the_kavita_key_stays_with_its_address(root, kavita_server, monkeypatch):
    assert root.put("/api/admin/connections/kavita", json={"key": KAVITA_KEY}).json()["kavita"]["ok"]
    assert _saved_url("kavita") == "http://127.0.0.1:5000"

    monkeypatch.setattr(settings, "kavita_url", "http://kavita.elsewhere.test:5000/")
    asked = len(kavita_server.calls)
    shown = root.get("/api/admin/connections").json()["kavita"]
    assert shown["saved"] and not shown["ok"]
    assert shown["detail"] == MOVED.format(name="Kavita key", url="http://kavita.elsewhere.test:5000")
    assert not root.post("/api/admin/connections/kavita/check").json()["kavita"]["ok"]
    comics = root.get("/api/comics/libraries")
    assert comics.status_code == 503 and "saved for another address" in comics.json()["detail"]
    assert len(kavita_server.calls) == asked  # the key went nowhere

    # Entered again, it's checked against the new address and kept for it.
    assert root.put("/api/admin/connections/kavita", json={"key": KAVITA_KEY}).json()["kavita"]["ok"]
    assert _saved_url("kavita") == "http://kavita.elsewhere.test:5000"
    assert root.get("/api/comics/libraries").status_code == 200


def test_the_audiobookshelf_admin_key_stays_with_its_address(root, abs_server, monkeypatch):
    key = abs_server.api_key("u-root")
    assert root.put("/api/admin/connections/abs_admin", json={"key": key}).json()["abs_admin"]["ok"]

    def sent_with_key() -> int:
        return sum(1 for _, _, headers in abs_server.calls if headers.get("authorization") == f"Bearer {key}")

    monkeypatch.setattr(settings, "abs_url", "http://abs.elsewhere.test:13378")
    before = sent_with_key()
    r = root.get("/api/admin/users")
    assert r.status_code == 503
    assert r.json()["detail"] == MOVED.format(
        name="Audiobookshelf admin key", url="http://abs.elsewhere.test:13378"
    )
    assert not root.post("/api/admin/connections/abs_admin/check").json()["abs_admin"]["ok"]
    assert sent_with_key() == before


def test_the_bindarr_key_stays_with_its_address(monkeypatch):
    hosts: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(200, json=[{"id": 1, "name": "Trending", "source": "hardcover"}])

    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(settings, "bindarr_url", "http://bindarr.test")
    with SessionLocal() as db:
        connections.save(db, connections.BINDARR, "bindarrKey123", "Robin", transport)
        assert db.get(Connection, connections.BINDARR).url == "http://bindarr.test"
        monkeypatch.setattr(settings, "bindarr_url", "http://bindarr.elsewhere.test")
        hosts.clear()
        with pytest.raises(connections.KeyForAnotherAddress):
            connections.key_for(db, connections.BINDARR)
        connections.check_again(db, connections.BINDARR, transport)
        assert db.get(Connection, connections.BINDARR).ok is False
    assert hosts == []


def test_keys_saved_before_addresses_were_kept_get_the_address_bookend_starts_with(app, monkeypatch):
    with SessionLocal() as db:
        db.add(Connection(kind=connections.KAVITA, key="old-key", ok=True, detail="Works."))
        db.add(
            Connection(kind=connections.NAVIDROME, key="pw", url="http://music.test", username="u", ok=True)
        )
        db.commit()
    with TestClient(app):  # starting runs connections.pin_addresses
        pass
    with SessionLocal() as db:
        assert db.get(Connection, connections.KAVITA).url == "http://127.0.0.1:5000"
        assert connections.key_for(db, connections.KAVITA) == "old-key"
        # A later start with another address marks it as not working.
        monkeypatch.setattr(settings, "kavita_url", "http://kavita.elsewhere.test:5000")
        connections.pin_addresses(db)
        row = db.get(Connection, connections.KAVITA)
        assert row.ok is False and "saved for another address" in row.detail
        # Navidrome keeps its own address and account (save_navidrome).
        assert db.get(Connection, connections.NAVIDROME).url == "http://music.test"
