"""Every whole number a route takes has bounds SQLite can hold, so a number
like 2^63 is answered 422 instead of reaching the database (a 500 before;
api/bounds.py). Walks the app's own API description, so a new route is
checked the day it's added."""

from __future__ import annotations

import re

import pytest

from .test_music import connect

LOWEST = -(2**63)
BIGGEST = 2**63 - 1
TOO_BIG = str(2**63)
TOO_SMALL = str(-(2**100))


def _schemas(app):
    spec = app.openapi()
    return spec, spec.get("components", {}).get("schemas", {})


def _integers_in(schema: dict, comps: dict, where: str, seen: tuple = ()):
    """(where, schema) for every integer inside a body schema."""
    if not isinstance(schema, dict):
        return
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        if name not in seen:
            yield from _integers_in(comps.get(name, {}), comps, f"{where}->{name}", (*seen, name))
        return
    for key in ("anyOf", "oneOf", "allOf"):
        for part in schema.get(key, []):
            yield from _integers_in(part, comps, where, seen)
    if schema.get("type") == "integer":
        yield where, schema
    for name, part in (schema.get("properties") or {}).items():
        yield from _integers_in(part, comps, f"{where}.{name}", seen)
    if "items" in schema:
        yield from _integers_in(schema["items"], comps, f"{where}[]", seen)
    if isinstance(schema.get("additionalProperties"), dict):
        yield from _integers_in(schema["additionalProperties"], comps, f"{where}{{}}", seen)


def _parameters(app):
    """(method, path, name, where, schema) for every integer path or query part."""
    spec, _ = _schemas(app)
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            for p in op.get("parameters", []):
                schema = p.get("schema", {})
                for option in [schema, *schema.get("anyOf", [])]:
                    if option.get("type") == "integer":
                        yield method, path, p["name"], p["in"], option


def _bodies(app):
    spec, comps = _schemas(app)
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            for kind, content in (op.get("requestBody", {}).get("content") or {}).items():
                yield from _integers_in(content.get("schema", {}), comps, f"{method.upper()} {path} [{kind}]")


def _low(schema):
    return schema.get("minimum", schema.get("exclusiveMinimum"))


def _high(schema):
    return schema.get("maximum", schema.get("exclusiveMaximum"))


def test_every_whole_number_has_bounds_sqlite_can_hold(app):
    found = [(f"{m.upper()} {p} {name}", s) for m, p, name, _, s in _parameters(app)] + list(_bodies(app))
    assert len(found) > 40
    problems = []
    for where, schema in found:
        low, high = _low(schema), _high(schema)
        if low is None or high is None:
            problems.append(f"{where}: no {'lower' if low is None else 'upper'} bound")
        elif not (LOWEST <= low and high <= BIGGEST):
            problems.append(f"{where}: {low}..{high} is more than SQLite holds")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("value", [TOO_BIG, TOO_SMALL])
def test_a_number_too_big_for_sqlite_is_turned_down(app, root, value):
    assert connect(root).status_code == 200  # so the music routes get as far as their numbers
    problems = []
    checked = 0
    for method, path, name, where, _ in _parameters(app):
        if where == "path":
            url = path.replace("{" + name + "}", value)
            url = re.sub(r"\{[^}]+\}", "1", url)
            params = None
        else:
            url = re.sub(r"\{[^}]+\}", "1", path)
            params = {name: value}
        r = root.request(method.upper(), url, params=params)
        checked += 1
        if r.status_code != 422:
            problems.append(f"{method.upper()} {path} {name}={value[:6]}...: {r.status_code}")
    assert checked > 20
    assert not problems, "\n".join(problems)


def test_a_time_too_far_ahead_is_turned_down(root):
    r = root.post(
        "/api/items/demo-1/place",
        json={"current_time": 1, "duration": 10, "listened_at": 2**63},
    )
    assert r.status_code == 422


def test_booklore_numbers_sqlite_cant_hold_are_dropped():
    from bookend.services import booklore, booklore_comics

    assert booklore._int(2**63) is None
    assert booklore._int("9223372036854775807") == BIGGEST
    assert booklore._int(float("inf")) is None
    assert booklore_comics._int(-(2**100)) is None
    assert booklore._ms(float("inf")) == 0
    assert booklore._ms(float("nan")) == 0
    assert booklore._ms(10**30) == 0
    assert booklore._ms(1_700_000_000) == 1_700_000_000_000
