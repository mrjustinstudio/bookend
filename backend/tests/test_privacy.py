"""The privacy policy: a whole page from the server, open to everyone."""

from __future__ import annotations

import pytest


@pytest.mark.parametrize("path", ["/privacy", "/privacy/"])
def test_the_privacy_page_is_open_and_complete(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    page = r.text
    assert "<h1>Bookend privacy policy</h1>" in page
    # What app stores look for, in the page itself rather than a script.
    for words in (
        "talks only\nto the Bookend server you sign in to",
        "No ads, no analytics and no tracking.",
        "No advertising ID",
        "No data is sold, and no data is shared with anyone.",
        "sign-in token, in the phone's secure storage",
        "Books you save to the phone",
        "listening place not yet sent to the server",
        "Delete my account",
        "<h2>Getting a copy of your data</h2>",
        "Passwords and sign-in keys are never in it.",
        "forgets the password",
        'href="mailto:hello@mrjustin.studio"',
    ):
        assert words in page, words
    assert "<script" not in page
    body = page.split("<body>")[1]
    assert body.count("@") == 2  # the contact address (link and text), and no other
    assert r.headers["x-frame-options"] == "DENY"


def test_the_privacy_page_needs_no_sign_in_and_sets_no_cookie(client):
    r = client.get("/privacy")
    assert "set-cookie" not in r.headers
