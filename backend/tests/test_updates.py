"""The daily new-version check (services/updates.py): what it asks GitHub,
what it offers, and that it stays quiet when it can't tell."""

from __future__ import annotations

import httpx

from bookend.db import SessionLocal
from bookend.services import updates

DAY = 24 * 3600
T = 1798761600


def github(app, release: dict | None = None, *, fail: bool = False):
    """A stand-in for GitHub's latest-release answer; what was asked."""
    asked: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if fail:
            raise httpx.ConnectError("offline")
        if release is None:
            return httpx.Response(200, json=[])  # nothing released yet
        return httpx.Response(200, json=release if isinstance(release, list) else [release])

    app.state.github_transport = httpx.MockTransport(handle)
    app.state.chores.github_transport = app.state.github_transport
    return asked


def release(tag: str, **extra) -> dict:
    return {
        "tag_name": tag,
        "html_url": f"https://github.com/mrjustinstudio/bookend/releases/tag/{tag}",
        "prerelease": False,
        "draft": False,
        **extra,
    }


def test_a_newer_release_is_offered_to_admins(app, root, kid):
    asked = github(app, release("v99.0.0", body="What's new"))
    r = root.post("/api/admin/updates/check")
    assert r.status_code == 200, r.text
    found = r.json()
    assert found["newer"] is True and found["latest"] == "99.0.0"
    assert found["url"] == "https://github.com/mrjustinstudio/bookend/releases/tag/v99.0.0"
    assert root.get("/api/admin/updates").json() == found
    assert root.get("/api/system/status").json()["updates"] == found
    assert kid.get("/api/admin/updates").status_code == 403
    assert kid.post("/api/admin/updates/check").status_code == 403

    # One plain request: no sign-in, no query, nothing about the server.
    [request] = asked
    assert request.method == "GET"
    assert str(request.url) == "https://api.github.com/repos/mrjustinstudio/bookend/releases?per_page=30"
    assert "authorization" not in request.headers and "cookie" not in request.headers
    assert request.headers["user-agent"] == "Bookend"


def test_pre_releases_and_older_releases_are_not_offered(app, root):
    for answer in (
        release("v99.0.0-beta.1"),
        release("v99.0.0", prerelease=True),
        release("v99.0.0", draft=True),
        release("nightly"),
        release("v0.0.1"),
    ):
        github(app, answer)
        assert root.post("/api/admin/updates/check").json()["newer"] is False, answer["tag_name"]


def test_an_odd_release_page_falls_back_to_the_releases_list(app, root):
    github(app, release("v99.0.0", html_url="https://example.com/elsewhere"))
    assert root.post("/api/admin/updates/check").json()["url"] == updates.RELEASES_URL


def test_offline_keeps_quiet_and_keeps_the_last_answer(app, root):
    github(app, release("v99.0.0"))
    root.post("/api/admin/updates/check")
    github(app, fail=True)
    r = root.post("/api/admin/updates/check")
    assert r.status_code == 200 and r.json()["latest"] == "99.0.0"
    github(app, None)  # nothing released yet
    assert root.post("/api/admin/updates/check").json()["newer"] is True


def test_the_check_can_be_turned_off(app, root):
    asked = github(app, release("v99.0.0"))
    root.post("/api/admin/updates/check")
    r = root.put("/api/admin/updates", json={"enabled": False})
    assert r.json()["enabled"] is False and r.json()["newer"] is False and r.json()["url"] is None
    assert root.post("/api/admin/updates/check").status_code == 409
    with SessionLocal() as db:
        assert updates.run_daily(db, app.state.github_transport, T + 10 * DAY) is None
    assert len(asked) == 1
    assert root.put("/api/admin/updates", json={"enabled": True}).json()["newer"] is True


def test_the_check_runs_once_a_day(app):
    asked = github(app, release("v99.0.0"))
    with SessionLocal() as db:
        assert updates.run_daily(db, app.state.github_transport, T) is not None
        assert updates.run_daily(db, app.state.github_transport, T + 3600) is None
        assert updates.run_daily(db, app.state.github_transport, T + DAY) is not None
    assert len(asked) == 2


def test_versions_compare_as_numbers():
    assert updates.is_newer("0.10.0", "0.9.0")
    assert updates.is_newer("v1.0.0", "0.9.9")
    assert not updates.is_newer("0.9.0", "0.9.0")
    assert not updates.is_newer("1.0.0-rc.1", "0.9.0")
    assert updates.parse("v1.2.3") == (1, 2, 3) and updates.parse("1.2") is None


def test_a_beta_hears_of_the_release_it_leads_to():
    # Someone on 0.10.0-beta.1 is told about 0.10.0 and anything newer, never about an older
    # release or another beta.
    assert updates.is_newer("v0.10.0", "0.10.0-beta.1")
    assert updates.is_newer("0.11.0", "0.10.0-beta.1")
    assert not updates.is_newer("0.9.0", "0.10.0-beta.1")
    assert not updates.is_newer("0.10.0-beta.2", "0.10.0-beta.1")
    assert not updates.is_newer("0.10.0", "0.10.0")
    assert not updates.is_newer("0.10.0", "0.0.0+unknown")


def test_the_version_is_spelled_as_the_release_tag_is():
    # Installed, Python spells a pre-release 0.10.0b1; Bookend shows and compares 0.10.0-beta.1.
    import tomllib
    from pathlib import Path

    import bookend

    assert bookend.semver("0.10.0b1") == "0.10.0-beta.1"
    assert bookend.semver("1.0.0rc2") == "1.0.0-rc.2"
    assert bookend.semver("1.0.0a3") == "1.0.0-alpha.3"
    assert bookend.semver("1.0.0") == "1.0.0"
    project = tomllib.loads(
        (Path(bookend.__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert bookend.__version__ == project["project"]["version"]


def test_updates_lists_each_release_with_its_notes(app, root, kid, monkeypatch):
    # As a server running a full release; a beta's own release is a pre-release, never kept.
    __version__ = "1.4.0"
    monkeypatch.setattr(updates, "__version__", __version__)
    github(
        app,
        [
            release(
                "v99.1.0",
                name="Bookend 99.1",
                body="## New\n- Faster search",
                published_at="2027-02-01T10:00:00Z",
            ),
            release("v99.2.0-beta.1", body="test version, never shown"),
            release(f"v{__version__}", body="This one"),
            release("v99.0.0", body="x" * (updates.NOTES_MOST + 50)),
            release("v99.0.0", body="the same tag twice"),
            {"tag_name": None},
            "not a release",
        ],
    )
    found = root.post("/api/admin/updates/check").json()
    assert found["latest"] == "99.1.0" and found["newer"] is True and found["behind"] == 2
    r = root.get("/api/admin/updates/releases")
    assert r.status_code == 200, r.text
    rows = r.json()["releases"]
    assert [x["version"] for x in rows] == ["99.1.0", "99.0.0", __version__]
    first = rows[0]
    assert first["name"] == "Bookend 99.1" and first["notes"] == "## New\n- Faster search"
    assert (
        first["published_at"] == "2027-02-01T10:00:00Z"
        and first["newer"] is True
        and first["current"] is False
    )
    assert len(rows[1]["notes"]) == updates.NOTES_MOST
    assert rows[2]["current"] is True and rows[2]["newer"] is False
    assert kid.get("/api/admin/updates/releases").status_code == 403
    # Turned off: nothing is offered and the count is gone.
    root.put("/api/admin/updates", json={"enabled": False})
    assert root.get("/api/admin/updates").json()["behind"] == 0
