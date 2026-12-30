"""Answers travel light over a slow connection: lists are squeezed (gzip),
an unchanged list comes back as "Not modified", covers and the web app's
code are kept on the device, and sign-in answers are never stored."""

import pytest

from bookend import main

from .fake_library import AUDIO, PHM


def test_library_lists_are_squeezed_and_fingerprinted(root):
    # Small answers (under 1,000 bytes) go as they are; this one is bigger.
    r = root.get(f"/api/libraries/{AUDIO}/shelves", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers["content-encoding"] == "gzip"
    assert "Accept-Encoding" in r.headers["vary"]
    tag = r.headers["etag"]
    assert tag.startswith('W/"')
    assert r.headers["cache-control"] == "private, no-cache"
    first = r.json()

    # Asked again with the fingerprint: nothing changed, so no body comes back.
    again = root.get(f"/api/libraries/{AUDIO}/shelves", headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.content == b""
    assert again.headers["etag"] == tag

    # A different answer has a different fingerprint and comes back whole.
    other = root.get(f"/api/libraries/{AUDIO}/items", headers={"If-None-Match": tag})
    assert other.status_code == 200 and other.headers["etag"] != tag
    assert other.json() != first


def test_sign_in_and_accounts_are_never_stored(root):
    for path in ("/api/auth/status", "/api/me/settings", "/api/auth/devices"):
        r = root.get(path)
        assert r.status_code == 200, path
        assert r.headers["cache-control"] == "no-store", path
        assert "etag" not in r.headers, path


def test_errors_get_no_fingerprint(client):
    r = client.get(f"/api/libraries/{AUDIO}/items")
    assert r.status_code == 401 and "etag" not in r.headers


def test_versioned_covers_are_kept_for_good(root):
    r = root.get(f"/api/items/{PHM}/cover", params={"v": "1765000000111", "width": 300})
    assert r.status_code == 200
    assert r.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert "content-encoding" not in r.headers  # pictures are packed already
    plain = root.get(f"/api/items/{PHM}/cover")
    assert plain.headers["cache-control"] == "private, max-age=86400"


@pytest.fixture
def web_app(tmp_path, monkeypatch, abs_server, kavita_server):
    (tmp_path / "assets").mkdir()
    (tmp_path / "foliate").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Bookend</title>" + " " * 2000)
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log('bookend');" * 200)
    (tmp_path / "foliate" / "view.js").write_text("export const view = 1;" * 100)
    monkeypatch.setattr(main, "STATIC_DIR", tmp_path)
    from fastapi.testclient import TestClient

    app = main.create_app(abs_transport=abs_server.transport, kavita_transport=kavita_server.transport)
    with TestClient(app) as c:
        yield c


def test_web_app_code_is_kept_and_the_page_is_checked(web_app):
    code = web_app.get("/assets/index-abc123.js", headers={"Accept-Encoding": "gzip"})
    assert code.status_code == 200
    assert code.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert code.headers["content-encoding"] == "gzip"

    page = web_app.get("/")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-cache"
    tag = page.headers["etag"]
    unchanged = web_app.get("/", headers={"If-None-Match": tag})
    assert unchanged.status_code == 304 and unchanged.content == b""
    # Any of the app's own addresses is the same page.
    assert web_app.get("/book/item-phm").headers["etag"] == tag

    module = web_app.get("/foliate/view.js")
    assert module.status_code == 200 and module.headers["cache-control"] == "public, max-age=3600"
    assert (
        web_app.get("/foliate/view.js", headers={"If-None-Match": module.headers["etag"]}).status_code == 304
    )


def test_pages_and_answers_turn_off_features_and_other_sites(web_app):
    """Permissions-Policy: no microphone, camera or location for any page;
    and nothing of Bookend's can be loaded by another site (CORP), nor can a
    page load another site's files (COEP)."""
    for r in (web_app.get("/"), web_app.get("/api/system/health")):
        policy = r.headers["permissions-policy"]
        for off in ("microphone=()", "camera=()", "geolocation=()", "payment=()", "usb=()"):
            assert off in policy
        for ours in ("autoplay=(self)", "clipboard-write=(self)", "fullscreen=(self)"):
            assert ours in policy
        assert r.headers["cross-origin-embedder-policy"] == "require-corp"
        assert r.headers["cross-origin-resource-policy"] == "same-origin"
        assert r.headers["cross-origin-opener-policy"] == "same-origin"
