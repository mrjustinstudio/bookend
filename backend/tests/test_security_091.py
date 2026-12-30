"""0.9.1: the security fixes for 0.9.0 (from 0.10.0-beta.1's security pass):
request sizes, pictures that decode huge, and the cross-site check. Made-up
people and pictures only."""

from __future__ import annotations

import io

from PIL import Image

from bookend.services import pictures

from .conftest import client_for
from .fake_library import PHM
from .test_pictures import jpeg, upload


def test_no_request_body_over_a_megabyte_is_read(app):
    # Anyone who reaches the server could send a body of any size, before signing in.
    with client_for(app) as anyone:
        huge = b'{"username": "' + b"a" * (2 * 1024 * 1024) + b'", "password": "x"}'
        r = anyone.post("/api/auth/login", content=huge, headers={"Content-Type": "application/json"})
        assert r.status_code == 413
        # An ordinary one still is.
        r = anyone.post("/api/auth/login", json={"username": "nobody", "password": "wrong password 1"})
        assert r.status_code != 413


def test_uploads_keep_their_own_larger_limits(root, abs_server):
    big = jpeg(1600, 1200, quality=100)
    padded = big + b"\0" * (1024 * 1024 + 10 - len(big))  # over 1 MB, under 10 MB
    assert len(padded) > 1024 * 1024
    r = upload(root, f"abs:{PHM}", padded)
    assert r.status_code == 200, r.text


def test_a_small_file_that_decodes_huge_is_turned_away_unread(root):
    buf = io.BytesIO()
    Image.new("L", (4100, 4100), 0).save(buf, "PNG")  # 16.8 million pixels in a few KB
    assert len(buf.getvalue()) < 200_000
    r = upload(root, f"abs:{PHM}", buf.getvalue())
    assert r.status_code == 413 and "too many pixels" in r.json()["detail"]


def test_a_big_jpeg_is_read_small_and_still_used(root):
    # 20 million pixels: over the limit for kinds read whole, fine for a JPEG.
    data, w, h = pictures.prepare(jpeg(5000, 4000))
    assert (w, h) == (2000, 1600) and data
    assert upload(root, f"abs:{PHM}", jpeg(5000, 4000)).status_code == 200


def test_basic_login_details_dont_skip_the_cross_site_check(root):
    # A browser adds these by itself for a password-protected proxy in front of Bookend.
    headers = {"Sec-Fetch-Site": "same-site", "Authorization": "Basic dXNlcjpwYXNz"}
    assert root.post("/api/auth/logout", headers=headers).status_code == 403
    assert root.get("/api/auth/me").status_code == 200  # still signed in
    # The phone apps' Bearer key still passes the check (they send no cookie).
    phone = {"Sec-Fetch-Site": "cross-site", "Authorization": "Bearer made-up"}
    assert root.post("/api/auth/logout", headers=phone).status_code != 403
