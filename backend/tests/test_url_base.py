"""Bookend under a path behind a reverse proxy (BOOKEND_URL_BASE): every
page and route answers under it, and without it too; the web app's page
names the base; redirects and the server's own pages point under it. With
no base (the default) nothing changes."""

from __future__ import annotations

import re

import httpx
import pytest
from pydantic import ValidationError

from bookend import main
from bookend.config import Settings, settings, tidy_url_base
from bookend.main import API_POLICY, PAGE_POLICY

from .conftest import KID, ROOT, client_for, sign_in
from .fake_library import PHM

PAGE = (
    '<!doctype html><html><head>\n    <base href="/">\n    <title>Bookend</title></head><body></body></html>'
)


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("", ""),
        ("/", ""),
        ("  ", ""),
        ("bookend", "/bookend"),
        ("/bookend", "/bookend"),
        ("/bookend/", "/bookend"),
        (" /books/bookend// ", "/books/bookend"),
        ("/my-books_1.0~x", "/my-books_1.0~x"),
    ],
)
def test_url_bases_are_tidied(typed, kept):
    assert tidy_url_base(typed) == kept


@pytest.mark.parametrize(
    "bad",
    [
        "/../etc",
        "/./x",
        "/book end",
        "/bookend?x=1",
        "/bookend#top",
        "/%2e%2e",
        "/a\\b",
        "/api",
        "/API/books",
    ],
)
def test_odd_url_bases_are_refused(bad):
    with pytest.raises(ValueError, match="BOOKEND_URL_BASE"):
        tidy_url_base(bad)
    with pytest.raises(ValidationError):
        Settings(url_base=bad)


def test_the_setting_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("BOOKEND_URL_BASE", "bookend/")
    assert Settings().url_base == "/bookend"
    monkeypatch.delenv("BOOKEND_URL_BASE")
    assert Settings().url_base == ""


def _app(abs_server, kavita_server):
    return main.create_app(
        abs_transport=abs_server.transport,
        kavita_transport=kavita_server.transport,
        abs_socket=abs_server.live.connect,
        match_pause=0,
        github_transport=httpx.MockTransport(lambda request: httpx.Response(404)),
    )


@pytest.fixture
def web_files(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(PAGE, newline="\n")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log('bookend');")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    monkeypatch.setattr(main, "STATIC_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def based(monkeypatch, web_files, abs_server, kavita_server):
    """Bookend at /bookend."""
    monkeypatch.setattr(settings, "url_base", "/bookend")
    return _app(abs_server, kavita_server)


@pytest.fixture
def at_root(web_files, abs_server, kavita_server):
    return _app(abs_server, kavita_server)


def test_routes_answer_under_the_base_and_without_it(based):
    with client_for(based) as c:
        for path in ("/bookend/api/auth/status", "/api/auth/status"):
            r = c.get(path)
            assert r.status_code == 200, path
            assert r.headers["content-type"].startswith("application/json")
            assert r.headers["content-security-policy"] == API_POLICY
        # Signed in under the base, the cookie works on the next request there.
        r = c.post("/bookend/api/auth/login", json=ROOT)
        assert r.status_code == 200, r.text
        assert c.get("/bookend/api/auth/status").json()["user"]["username"] == "Robin"


def test_only_the_whole_base_comes_off(based):
    # /bookend-old is another path: it isn't Bookend's API, so the web app's page answers.
    with client_for(based) as c:
        r = c.get("/bookend-old/api/auth/status")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize("path", ["/bookend", "/bookend/", "/bookend/book/1", "/", "/book/1"])
def test_the_page_names_the_base(based, path):
    with client_for(based) as c:
        r = c.get(path)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/html")
        assert '<base href="/bookend/">' in r.text and '<base href="/">' not in r.text
        assert r.headers["content-security-policy"] == PAGE_POLICY
        assert r.headers["cache-control"] == "no-cache"
        # Unchanged since last time: "Not modified", no body.
        again = c.get(path, headers={"If-None-Match": r.headers["etag"]})
        assert again.status_code == 304 and again.content == b""


def test_the_web_apps_files_come_under_the_base(based):
    with client_for(based) as c:
        code = c.get("/bookend/assets/index-abc123.js")
        assert code.status_code == 200 and "bookend" in code.text
        assert code.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert c.get("/bookend/favicon.svg").text == "<svg/>"


def test_an_older_page_without_a_base_gets_one(based, web_files):
    (web_files / "index.html").write_text("<!doctype html><html><head><title>Bookend</title></head></html>")
    with client_for(based) as c:
        assert '<head>\n    <base href="/bookend/">' in c.get("/bookend/").text


def test_at_the_root_the_page_is_sent_as_it_is(at_root):
    with client_for(at_root) as c:
        r = c.get("/book/1")
        assert r.text == PAGE
        assert c.get("/book/1", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
        # A path that only looks like a base is a page of the web app.
        assert c.get("/bookend/api/auth/status").headers["content-type"].startswith("text/html")


def _page_pass(app) -> str:
    phone = client_for(app)
    r = phone.post("/bookend/api/auth/login", json={**KID, "device": "Pixel 9", "want_token": True})
    assert r.status_code == 200, r.text
    phone.cookies.clear()
    token = r.json()["token"]
    return phone.post("/bookend/api/auth/page-pass", headers={"Authorization": f"Bearer {token}"}).json()[
        "code"
    ]


def test_the_phones_page_pass_leads_under_the_base(based):
    code = _page_pass(based)
    page = client_for(based)
    # The phone asks from its server address (which ends in /bookend), with
    # the page from the root of Bookend.
    r = page.get(f"/bookend/api/auth/page?code={code}&next=/read/{PHM}", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == f"/bookend/read/{PHM}?in_app=1"
    assert page.get("/bookend/api/auth/status").json()["user"]["username"] == "kid"


def test_a_page_pass_still_stays_on_bookend(based):
    code = _page_pass(based)
    r = client_for(based).get(
        "/bookend/api/auth/page", params={"code": code, "next": "//evil.example/x"}, follow_redirects=False
    )
    assert r.headers["location"] == "/bookend/?in_app=1"


def test_the_privacy_page_points_under_the_base(based):
    with client_for(based) as c:
        page = c.get("/bookend/privacy").text
    assert 'href="/bookend/favicon.svg"' in page
    assert 'href="/bookend/">Back to Bookend' in page
    assert 'href="mailto:hello@mrjustin.studio"' in page
    assert 'href="/favicon.svg"' not in page


def test_the_privacy_page_at_the_root_is_unchanged(at_root):
    with client_for(at_root) as c:
        page = c.get("/privacy").text
    assert 'href="/favicon.svg"' in page and 'href="/">Back to Bookend' in page


def test_the_api_docs_point_under_the_base(based):
    with client_for(based) as c:
        r = c.get("/bookend/docs")
        assert r.status_code == 200
        assert 'href="/bookend/openapi.json"' in r.text
        assert 'href="#schemas"' in r.text  # links within the page stay as they are
        assert c.get("/bookend/openapi.json").json()["info"]["title"] == "Bookend API"


def test_signed_in_pages_work_under_the_base(based):
    with client_for(based) as c:
        assert c.post("/bookend/api/auth/login", json=ROOT).status_code == 200
        r = c.get(f"/bookend/api/items/{PHM}")
        assert r.status_code == 200
        # Addresses in answers stay from the root of Bookend: apps put their
        # server address (with the base) in front, the website its base.
        assert r.json()["cover"].startswith(f"/api/items/{PHM}/cover")


def test_the_root_admin_can_still_sign_in_on_the_port(based):
    # The container's health check and someone on the home network reach the
    # port without the base.
    assert sign_in(based, ROOT).get("/api/auth/status").json()["user"]["username"] == "Robin"


# The ways main's check (shared notes, url-base-twice-test.py) writes the base
# more than once. Bindarr once let every route through signed out like this.
TWICE = (
    "/bookend/bookend",
    "/bookend/bookend/bookend",
    "/bookend//bookend",
    "/bookend/",
    "/Bookend/bookend",
    "/bookend/./bookend",
    "/bookend/%62ookend",
)


def test_the_url_base_twice_never_gets_past_sign_in(based):
    """Every route that needs signing in, signed out, with the base once (401)
    and written twice or three times: a page (the web app) or "no such thing"
    is fine; an answer from the route itself is not."""
    from bookend.openapi import who_may_call

    routes = sorted(
        (m, re.sub(r"\{[^}]+\}", "1", p)) for (m, p), need in who_may_call().items() if need and m != "head"
    )
    assert len(routes) > 150
    leaks = []
    with client_for(based) as c:
        for method, path in routes:
            body = {} if method in ("get", "delete") else {"json": {}}
            assert c.request(method, f"/bookend{path}", **body).status_code == 401, (method, path)
            for twice in TWICE:
                r = c.request(method, f"http://testserver{twice}{path}", **body)
                page = "text/html" in r.headers.get("content-type", "")
                no_such = (
                    r.status_code == 404
                    and r.headers.get("content-type", "").startswith("application/json")
                    and r.json() == {"detail": "Not Found"}
                )
                if not (r.status_code in (401, 403, 405, 307, 308) or page or no_such):
                    leaks.append((method, twice + path, r.status_code))
    assert leaks == []
