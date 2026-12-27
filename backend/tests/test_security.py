"""The security review's fixes (Dec 10 2026): page rules, cross-site changes,
re-checking people with Audiobookshelf, the phone's page pass, audio-only
audio routes and the root account."""

import httpx
import pytest

from bookend.main import API_POLICY, PAGE_POLICY

from .conftest import KID, client_for, sign_in
from .fake_library import PHM


def _phone(app, who=KID):
    c = client_for(app)
    r = c.post("/api/auth/login", json={**who, "device": "Pixel 9", "want_token": True})
    assert r.status_code == 200, r.text
    c.cookies.clear()  # phones use their key, not a cookie
    return c, r.json()["token"]


def _forget_checks(app):
    app.state.abs_checks.clear()


# --- page rules and headers ---------------------------------------------------


def test_api_answers_carry_the_sandbox_rules(root):
    r = root.get("/api/auth/status")
    assert r.headers["content-security-policy"] == API_POLICY
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_page_rules_keep_scripts_to_bookends_own_files():
    rules = dict(part.split(" ", 1) for part in PAGE_POLICY.split("; "))
    assert rules["script-src"] == "'self'"  # no inline, no blob:, no eval: a book's scripts never run
    assert rules["object-src"] == "'none'"
    # Not 'none': the reader's blob: book pages inherit the policy, and WebKit (Safari, iPhones)
    # then won't show them in the reader's own frame. 'self' still keeps other sites out.
    assert rules["frame-ancestors"] == "'self'"
    assert "blob:" in rules["frame-src"]  # the reader's book pages
    assert "data:" in rules["media-src"]  # the player's built-in silence that unlocks audio on iPhones


def test_home_screen_manifest_is_served_as_one():
    import mimetypes

    import bookend.main  # noqa: F401  (registers the type)

    assert mimetypes.guess_type("manifest.webmanifest")[0] == "application/manifest+json"


def test_no_public_api_docs(client):
    # With the web app built, unknown paths get its page (200); never the API's description.
    spec = client.get("/openapi.json")
    assert spec.status_code in (404, 200)
    assert '"openapi"' not in spec.text
    assert client.get("/docs").status_code in (404, 200)  # 200 only as the web app's own page
    assert "swagger" not in client.get("/docs").text.lower()


# --- changes sent from other sites ---------------------------------------------


def test_changes_from_another_site_with_the_cookie_are_turned_down(root):
    for site in ("cross-site", "same-site"):
        r = root.post("/api/auth/logout", headers={"Sec-Fetch-Site": site})
        assert r.status_code == 403
    assert root.get("/api/auth/me").status_code == 200  # still signed in
    r = root.patch("/api/me/settings", json={"player": {}}, headers={"Sec-Fetch-Site": "same-origin"})
    assert r.status_code != 403


def test_phones_and_reading_are_not_caught(app):
    phone, token = _phone(app)
    r = phone.post(
        "/api/auth/page-pass", headers={"Authorization": f"Bearer {token}", "Sec-Fetch-Site": "cross-site"}
    )
    assert r.status_code == 200
    root = sign_in(app, {"username": "Robin", "password": "root password 1"})
    assert root.get("/api/auth/status", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


# --- Audiobookshelf stays in charge -------------------------------------------


def test_someone_turned_off_in_audiobookshelf_is_signed_out(app, abs_server):
    kid = sign_in(app, KID)
    assert kid.get("/api/me/settings").status_code == 200
    abs_server.active["u-kid"] = False  # turned off in ABS itself, not on Bookend's Users page
    assert kid.get("/api/me/settings").status_code == 200  # checked less than 10 minutes ago
    _forget_checks(app)
    assert kid.get("/api/me/settings").status_code == 401
    assert kid.get("/api/auth/status").json()["user"] is None


def test_an_admin_demoted_in_audiobookshelf_loses_the_admin_pages(app, abs_server):
    root = sign_in(app, {"username": "Robin", "password": "root password 1"})
    assert root.get("/api/admin/connections").status_code == 200
    abs_server.users["robin"]["type"] = "user"
    _forget_checks(app)
    assert root.get("/api/admin/connections").status_code == 403
    assert root.get("/api/auth/status").json()["user"]["is_admin"] is False


def test_admin_pages_wait_for_audiobookshelf_but_reading_does_not(app, abs_server):
    root = sign_in(app, {"username": "Robin", "password": "root password 1"})
    _forget_checks(app)
    abs_server.down = True
    assert root.get("/api/admin/connections").status_code == 503
    assert root.get("/api/me/settings").status_code == 200


# --- the sign-in limit ---------------------------------------------------------


def test_wrong_passwords_lock_that_user_name_not_everyone(app):
    for i in range(10):
        c = client_for(app, f"10.0.0.{i}")
        assert c.post("/api/auth/login", json={"username": "kid", "password": "nope nope"}).status_code == 401
    c = client_for(app, "10.0.0.99")
    assert c.post("/api/auth/login", json=KID).status_code == 429
    sign_in(app, {"username": "Robin", "password": "root password 1"}, ip="10.0.0.99")


def test_a_try_audiobookshelf_never_answered_doesnt_count(app, abs_server):
    abs_server.down = True
    c = client_for(app)
    for _ in range(6):
        assert c.post("/api/auth/login", json=KID).status_code == 502
    abs_server.down = False
    assert c.post("/api/auth/login", json=KID).status_code == 200


# --- the phone's page pass -----------------------------------------------------


def test_a_page_pass_signs_the_page_in_with_a_cookie_scripts_cant_read(app):
    phone, token = _phone(app)
    r = phone.post("/api/auth/page-pass", headers={"Authorization": f"Bearer {token}"})
    code = r.json()["code"]
    page = client_for(app)
    r = page.get(f"/api/auth/page?code={code}&next=/read/{PHM}", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == f"/read/{PHM}?in_app=1"
    cookie = r.headers["set-cookie"]
    assert "bookend_session=" in cookie and "HttpOnly" in cookie
    assert page.get("/api/auth/status").json()["user"]["username"] == "kid"
    # One use only.
    again = client_for(app).get(f"/api/auth/page?code={code}&next=/", follow_redirects=False)
    assert again.status_code == 401


@pytest.mark.parametrize("bad", ["//evil.example/x", "https://evil.example/", "/\\evil.example", "read"])
def test_a_page_pass_only_leads_to_bookends_own_pages(app, bad):
    phone, token = _phone(app)
    code = phone.post("/api/auth/page-pass", headers={"Authorization": f"Bearer {token}"}).json()["code"]
    r = client_for(app).get("/api/auth/page", params={"code": code, "next": bad}, follow_redirects=False)
    assert r.headers["location"] == "/?in_app=1"


def test_a_page_pass_marks_the_page_as_inside_the_app(app):
    phone, token = _phone(app)
    code = phone.post("/api/auth/page-pass", headers={"Authorization": f"Bearer {token}"}).json()["code"]
    r = client_for(app).get(
        "/api/auth/page", params={"code": code, "next": "/comics?page=2#top"}, follow_redirects=False
    )
    assert r.headers["location"] == "/comics?page=2&in_app=1#top"


def test_page_passes_are_for_phones_only(root, app):
    assert root.post("/api/auth/page-pass").status_code == 400  # a browser, with its cookie
    assert client_for(app).post("/api/auth/page-pass").status_code == 401
    assert client_for(app).get("/api/auth/page?code=made-up", follow_redirects=False).status_code == 401


def test_a_page_pass_from_another_site_is_refused(app):
    phone, token = _phone(app)
    code = phone.post("/api/auth/page-pass", headers={"Authorization": f"Bearer {token}"}).json()["code"]
    r = client_for(app).get(
        f"/api/auth/page?code={code}", headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False
    )
    assert r.status_code == 401
    assert "set-cookie" not in r.headers


# --- audio routes pass on only audio --------------------------------------------


def test_the_audio_route_refuses_a_web_page_in_the_books_folder(root, abs_server, monkeypatch):
    page = httpx.Response(200, content=b"<script>alert(1)</script>", headers={"content-type": "text/html"})
    monkeypatch.setattr(abs_server.library, "audio", lambda request: page)
    r = root.get(f"/api/items/{PHM}/audio/100")
    assert r.status_code == 415
    assert b"<script>" not in r.content


# --- the root account ------------------------------------------------------------


def test_only_root_changes_or_removes_root(app, root, abs_server):
    abs_server.users["kid"]["type"] = "admin"  # another admin, set in ABS
    r = root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")})
    assert r.status_code == 200, r.text
    boss = sign_in(app, KID)
    r = boss.patch("/api/admin/users/u-root", json={"password": "a brand new one"})
    assert r.status_code == 403
    assert abs_server.users["robin"]["password"] == "root password 1"
    assert boss.delete("/api/admin/users/u-root").status_code == 403
    r = boss.patch("/api/admin/users/u-guest", json={"can_download": True})
    assert r.status_code == 200
