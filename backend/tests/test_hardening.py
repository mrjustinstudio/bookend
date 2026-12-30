"""Fixes from the security and quality pass (2026-12-30): request sizes,
pictures that decode huge, keys in logs, the cross-site check, cloud-settings
addresses and the saved Navidrome password."""

from __future__ import annotations

import io

import httpx
import pytest
from PIL import Image

from bookend.db import SessionLocal
from bookend.logbuffer import redact
from bookend.models import Connection
from bookend.services import booklore, connections, rating_lookups

from .test_pictures import jpeg, upload


def test_no_request_body_over_a_megabyte_is_read(app):
    from .conftest import client_for

    with client_for(app) as anyone:
        huge = b'{"username": "' + b"a" * (2 * 1024 * 1024) + b'", "password": "x"}'
        r = anyone.post("/api/auth/login", content=huge, headers={"Content-Type": "application/json"})
        assert r.status_code == 413
        # An ordinary one still is.
        r = anyone.post("/api/auth/login", json={"username": "nobody", "password": "wrong password 1"})
        assert r.status_code != 413


def test_uploads_keep_their_own_larger_limits(root, abs_server):
    from .fake_library import PHM

    big = jpeg(1600, 1200, quality=100)
    padded = big + b"\0" * (1024 * 1024 + 10 - len(big))  # over 1 MB, under 10 MB
    assert len(padded) > 1024 * 1024
    r = upload(root, f"abs:{PHM}", padded)
    assert r.status_code == 200, r.text


def test_a_small_file_that_decodes_huge_is_turned_away_unread(root):
    from .fake_library import PHM

    buf = io.BytesIO()
    Image.new("L", (4100, 4100), 0).save(buf, "PNG")  # 16.8 million pixels in a few KB
    assert len(buf.getvalue()) < 200_000
    r = upload(root, f"abs:{PHM}", buf.getvalue())
    assert r.status_code == 413 and "too many pixels" in r.json()["detail"]


def test_keys_and_page_passes_in_addresses_never_reach_the_log():
    line = "GET https://www.googleapis.com/books/v1/volumes?q=isbn%3A1&key=AIzaMadeUpKey0123456789 403"
    assert "AIza" not in redact(line) and "key=***" in redact(line)
    assert "abc123" not in redact("GET /api/auth/page?code=abc123&next=%2F")
    assert redact("Kavita answered with status code: 404") == "Kavita answered with status code: 404"
    request = httpx.Request("GET", "https://www.googleapis.com/books/v1/volumes?key=AIzaMadeUp")
    error = httpx.HTTPStatusError("403", request=request, response=httpx.Response(403, request=request))
    assert rating_lookups._why(error) == "it answered 403"


def test_basic_login_details_dont_skip_the_cross_site_check(root):
    # A browser adds these by itself for a password-protected proxy in front of Bookend.
    headers = {"Sec-Fetch-Site": "same-site", "Authorization": "Basic dXNlcjpwYXNz"}
    assert root.post("/api/auth/logout", headers=headers).status_code == 403
    assert root.get("/api/auth/me").status_code == 200  # still signed in


@pytest.mark.parametrize(
    "address",
    [
        "http://169.254.169.254",
        "http://2852039166",
        "http://0xA9FEA9FE/latest",
        "http://[fe80::1]:6060",
        "http://[::ffff:169.254.169.254]",
        "http://[fd00:ec2::254]",
    ],
)
def test_a_cloud_servers_own_settings_address_isnt_a_booklore(address):
    with pytest.raises(booklore.Problem):
        booklore.clean_address(address)


@pytest.mark.parametrize(
    "address", ["http://192.168.1.20:6060", "http://127.0.0.1:6060", "http://booklore:6060"]
)
def test_home_addresses_still_are(address):
    assert booklore.clean_address(address) == address


def test_the_saved_navidrome_password_only_goes_where_it_was_typed_for():
    with SessionLocal() as db:
        db.merge(
            Connection(
                kind=connections.NAVIDROME, key="saved password", url="http://music.lan:4533", username="me"
            )
        )
        db.commit()
        for url, user in (("http://elsewhere.example:4533", "me"), ("http://music.lan:4533", "someone")):
            with pytest.raises(connections.KeyProblem):
                connections.save_navidrome(db, url, user, "", by="test")
        db.delete(db.get(Connection, connections.NAVIDROME))
        db.commit()
