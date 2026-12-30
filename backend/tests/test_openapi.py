"""docs/openapi.json: up to date, and only what other apps should use. And the
full description the quality checks read: every route, marked with who may
call it."""

import inspect
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from bookend.main import create_app
from bookend.openapi import (
    CHECKED_INSIDE,
    PUBLIC,
    SIGN_IN_IF_ANY,
    SIGNED_IN,
    _api_routes,
    full_spec,
    public_spec,
    who_may_call,
)

FILE = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def test_the_file_is_up_to_date():
    """A change to a public route has to change docs/openapi.json too."""
    have = json.loads(FILE.read_text(encoding="utf-8"))
    assert have == public_spec(create_app()), (
        "docs/openapi.json is out of date. Run: python scripts/export_openapi.py"
    )


def test_no_admin_route_is_described():
    needs = who_may_call()
    assert [key for key in PUBLIC if "admin" in needs[key]] == []
    assert not [path for _, path in PUBLIC if path.startswith("/api/admin")]


def test_routes_say_whether_they_need_signing_in():
    spec = public_spec(create_app())
    needs = who_may_call()
    for method, path in PUBLIC:
        security = spec["paths"][path][method]["security"]
        if needs[(method, path)]:
            assert security == SIGNED_IN, path
            assert "401" in spec["paths"][path][method]["responses"], path
        elif (method, path) in SIGN_IN_IF_ANY:
            assert security == [{}, *SIGNED_IN], path
        else:
            assert security == [], path


def test_comic_routes_mention_the_permission():
    spec = public_spec(create_app())
    needs = who_may_call()
    comics = [key for key in PUBLIC if "comics" in needs[key]]
    assert comics
    for method, path in comics:
        op = spec["paths"][path][method]
        assert "Can read comics" in op["description"], path
        assert "403" in op["responses"], path


def test_every_described_route_has_its_own_words():
    for key, doc in PUBLIC.items():
        assert doc.summary.strip() and doc.more.strip(), key
    ops = [doc.op for doc in PUBLIC.values()]
    assert len(ops) == len(set(ops))


def test_the_description_explains_signing_in():
    spec = public_spec(create_app())
    about = spec["info"]["description"]
    assert "Authorization: Bearer" in about and "want_token" in about
    schemes = spec["components"]["securitySchemes"]
    assert schemes["bearerAuth"]["scheme"] == "bearer"
    assert schemes["cookieAuth"]["name"] == "bookend_session"


def _operations(spec: dict) -> dict:
    return {
        (method, path): op
        for path, item in spec["paths"].items()
        for method, op in item.items()
        if method in ("get", "put", "post", "delete", "patch")
    }


def test_the_full_description_marks_who_may_call_every_route():
    ops = _operations(full_spec(create_app()))
    needs = who_may_call()
    assert set(ops) == {key for key in needs if key[0] != "head" and key[1] != "/api/auth/page"}
    for key, op in ops.items():
        need = needs[key] | ({CHECKED_INSIDE[key]} if key in CHECKED_INSIDE else set())
        assert op.get("x-admin-only", False) == ("admin" in need), key
        if need:
            assert op["security"] == SIGNED_IN, key
        elif key in SIGN_IN_IF_ANY:
            assert op["security"] == [{}, *SIGNED_IN], key
        else:
            assert op["security"] == [], key
        assert op.get("x-needs", []) == [n for n in ("comics", "music", "download") if n in need], key
    assert sum(1 for op in ops.values() if op.get("x-admin-only")) > 60
    assert ops[("get", "/api/music/albums")]["x-needs"] == ["music"]
    assert ops[("get", "/api/comics/series/{series_id}")]["x-needs"] == ["comics"]


def test_every_route_that_checks_saving_itself_is_listed():
    """A route that refuses people who may not save books, in its own code
    rather than through a dependency, has to be in CHECKED_INSIDE, or the
    quality checks would take its 403 for a broken guard."""
    found = set()
    for route in _api_routes():
        if re.search(r"if not [\w.]*can_download", inspect.getsource(route.endpoint)):
            found |= {(method.lower(), "/api" + route.path) for method in route.methods}
    assert found == {key for key, need in CHECKED_INSIDE.items() if need == "download"}


def test_python_m_bookend_openapi_writes_the_full_description(tmp_path):
    env = {**os.environ, "BOOKEND_DATA_DIR": str(tmp_path)}
    out = subprocess.run(
        [sys.executable, "-m", "bookend.openapi"], env=env, capture_output=True, check=True, cwd=tmp_path
    )
    spec = json.loads(out.stdout)
    assert spec == json.loads(json.dumps(full_spec(create_app())))
