"""Every API route's guard, from the app's own list of what each one asks of
the caller (bookend/openapi.py who_may_call), so a new route is checked the
day it's added (ASVS 4.1, roles; the quality pass, B.1).

1. Signed out, every route that needs signing in answers 401.
2. As kid (signed in, not an admin), every admin route answers 403.
3. Neither ever answers 500 or above, and neither do the open routes.

Path parts become "1" and bodies "{}": a guard answers before the values are
looked at, so that's enough to see it. Only refusals are asked for, so no
route does anything."""

from __future__ import annotations

import re

from bookend.openapi import who_may_call

from .conftest import client_for

METHODS = {"get", "post", "put", "patch", "delete"}


def _routes() -> list[tuple[str, str, set[str]]]:
    found = [(m, p, needs) for (m, p), needs in who_may_call().items() if m in METHODS]
    return sorted(found)


def _call(client, method: str, path: str):
    url = re.sub(r"\{[^}]+\}", "1", path)
    if method in ("get", "delete"):
        return client.request(method.upper(), url)
    return client.request(method.upper(), url, json={})


def test_the_list_covers_the_routes():
    routes = _routes()
    assert len(routes) > 150
    assert sum(1 for *_, needs in routes if "admin" in needs) > 40
    assert ("get", "/api/me/export", {"signed-in"}) in routes
    assert ("get", "/api/system/diagnostics", {"admin", "signed-in"}) in routes or any(
        m == "get" and p == "/api/system/diagnostics" and "admin" in n for m, p, n in routes
    )


def test_signed_out_every_guarded_route_answers_401(app):
    problems = []
    with client_for(app) as anyone:
        for method, path, needs in _routes():
            r = _call(anyone, method, path)
            if needs & {"signed-in", "admin"} and r.status_code != 401:
                problems.append(f"{method.upper()} {path}: {r.status_code}, not 401")
            elif r.status_code >= 500:
                problems.append(f"{method.upper()} {path}: {r.status_code}")
    assert not problems, "\n".join(problems)


def test_someone_not_an_admin_gets_403_from_every_admin_route(kid):
    problems = []
    for method, path, needs in _routes():
        if "admin" not in needs:
            continue
        r = _call(kid, method, path)
        if r.status_code != 403:
            problems.append(f"{method.upper()} {path}: {r.status_code}, not 403")
    assert not problems, "\n".join(problems)
