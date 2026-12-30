"""Live API docs at /docs and the description at /openapi.json (bookend/apidocs.py)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from bookend import apidocs

FILE = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def test_openapi_json_is_the_published_file(app):
    with TestClient(app) as c:
        r = c.get("/openapi.json")
    assert r.status_code == 200
    assert r.json() == json.loads(FILE.read_text(encoding="utf-8"))


def test_the_docs_page_is_open_and_lists_every_described_route(app):
    with TestClient(app) as c:
        r = c.get("/docs")
        assert c.get("/docs/").status_code == 200
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    page = r.text
    spec = json.loads(FILE.read_text(encoding="utf-8"))
    for path, item in spec["paths"].items():
        for op in item.values():
            assert f'id="{op["operationId"]}"' in page, op["operationId"]
            assert f"<code>{path}</code>" in page, path
    # Plain HTML: no script, nothing from elsewhere, light and dark.
    assert "<script" not in page
    assert "http://" not in page.replace('href="http', "")
    assert "prefers-color-scheme: light" in page
    assert "Authorization: Bearer" in page and "<h2>Signing in</h2>" in page
    assert 'href="#schema-Error"' in page
    # And it gets Bookend's page policy (scripts only from Bookend).
    assert "script-src 'self'" in r.headers["content-security-policy"]


def test_admin_routes_stay_out_of_the_docs(app):
    with TestClient(app) as c:
        page = c.get("/docs").text
    assert "/api/admin/" not in page


def test_markdown_escapes_and_formats():
    out = apidocs.markdown(
        "## Head\n\nSay `<b>` and **bold**.\n\n1. One\n   more\n2. Two\n\n- [Link](https://example.com/x)"
    )
    assert "<h2>Head</h2>" in out
    assert "<code>&lt;b&gt;</code>" in out and "<strong>bold</strong>" in out
    assert "<ol><li>One more</li><li>Two</li></ol>" in out
    assert '<a href="https://example.com/x">Link</a>' in out
    assert "<script" not in apidocs.markdown("<script>alert(1)</script>")
