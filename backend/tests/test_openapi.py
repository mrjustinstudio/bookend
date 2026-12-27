"""docs/openapi.json: up to date, and only what other apps should use."""

import json
from pathlib import Path

from bookend.main import create_app
from bookend.openapi import PUBLIC, SIGN_IN_IF_ANY, SIGNED_IN, public_spec, who_may_call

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
