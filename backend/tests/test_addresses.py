"""An address or key Bookend can't use is turned down with words that say what's wrong, never
a 500 (Bookend's first public quality run found a 500 here): Navidrome's and BookLore's
address boxes, each key, and the server's own address settings."""

from __future__ import annotations

import pytest

from bookend.addresses import web_address
from bookend.config import settings

NOT_ADDRESSES = [
    "",
    "0",
    "00000000",
    "ftp://x.example",
    "http://",
    "http:///x",
    "javascript:alert(1)",
    "http://[::1",
    "http://a b",
    "httpx://host",
    "http://host:99999",
    "http://-bad-.example",
    "http://a..b",
]
KEYS = [
    "kéy-12345678",
    "ключ12345678",
    "😀😀😀😀😀😀😀😀",
    "key 1234 5678",
    "key\n12345678",
    "key\x0012345678",
]
KINDS = ["kavita", "bindarr", "abs_admin", "google_books"]


@pytest.mark.parametrize(
    "text",
    ["http://kavita:5000", "https://example.com/bookend", "http://192.168.1.20:6060", "http://[::1]:4533",
     "http://my_service", "http://bücher.example"],
)  # fmt: skip
def test_web_addresses_are_taken(text):
    assert web_address(text) is not None


@pytest.mark.parametrize("text", NOT_ADDRESSES)
def test_anything_else_is_not_a_web_address(text):
    assert web_address(text) is None


@pytest.mark.parametrize("url", NOT_ADDRESSES)
def test_navidrome_says_what_is_wrong_with_an_address(root, url):
    r = root.put(
        "/api/admin/connections/navidrome", json={"url": url, "username": "Robin", "password": "x" * 8}
    )
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "Type Navidrome's whole address, starting with http:// or https://."


@pytest.mark.parametrize("url", NOT_ADDRESSES[1:])  # "" turns the move-over off
def test_booklore_says_what_is_wrong_with_an_address(root, url):
    r = root.put("/api/admin/move-over", json={"address": url})
    assert r.status_code == 400, r.text
    assert "like http://booklore:6060" in r.json()["detail"]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("key", KEYS)
def test_a_key_that_couldnt_be_sent_is_turned_down(root, kind, key):
    # Letters outside plain ASCII can't go in a request's headers: before, Kavita's and
    # Audiobookshelf's checks crashed on them (500). The url and username are ignored here.
    r = root.put(f"/api/admin/connections/{kind}", json={"key": key, "username": "Robin", "url": "0"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"].startswith("That doesn't look like a key")
    assert root.get("/api/admin/connections").json()[kind]["saved"] is False


@pytest.mark.parametrize(
    ("field", "kind", "name"),
    [("abs_url", "abs_admin", "BOOKEND_ABS_URL"), ("kavita_url", "kavita", "BOOKEND_KAVITA_URL"),
     ("bindarr_url", "bindarr", "BOOKEND_BINDARR_URL")],
)  # fmt: skip
@pytest.mark.parametrize("url", ["0", "ftp://x.example", "http://a b", "http://[::1"])
def test_a_server_address_setting_that_isnt_one_is_named(root, monkeypatch, field, kind, name, url):
    monkeypatch.setattr(settings, field, url)
    r = root.put(f"/api/admin/connections/{kind}", json={"key": "plainKey12345678"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        f"Bookend's {name} setting isn't a web address (it should start with http:// or https://)."
        " Fix it, then start Bookend again."
    )
