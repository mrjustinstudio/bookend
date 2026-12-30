"""Who each API route answers, checked on the running copy
(.github/workflows/quality.yml), from the full API description the image
itself writes (python -m bookend.openapi, which marks every route).

1. Signed out, every route the description marks as needing sign-in
   (`security` without an empty choice) answers 401.
2. As kid, who isn't an admin and may not read comics, hear music or save
   books, every route marked `x-admin-only` answers 403, and so does every
   route whose `x-needs` names one of those.
3. Every other GET answers kid with neither 401 nor 403.
4. Nothing answers 500 or above.
5. The API description the copy serves to anyone (/openapi.json, the same as
   docs/openapi.json) holds no admin route.

Path parts become "1" and bodies "{}": a guard answers before the values are
looked at, so that's enough to see it. Needs BOOKEND_URL and
BOOKEND_MEMBER_TOKEN (start_copy.sh sets them) and the description's file as
its argument. Standard library only.
"""

# ruff: noqa: T201, S310 -- a CI script: it prints its findings, and opens only BOOKEND_URL.

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request

BASE = os.environ["BOOKEND_URL"].rstrip("/")
METHODS = ("get", "post", "put", "patch", "delete")
# What kid may not do (backend/tests/fake_abs.py's kid, as the demo has them).
KID_LACKS = {"comics", "music", "download"}


def call(method: str, path: str, token: str | None = None) -> tuple[int, bytes]:
    data = b"{}" if method != "get" else None
    req = urllib.request.Request(BASE + path, data=data, method=method.upper())
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def main() -> int:
    member = os.environ["BOOKEND_MEMBER_TOKEN"]
    with open(sys.argv[1], encoding="utf-8") as f:
        spec = json.load(f)
    problems: list[str] = []

    ops = [
        (method, path, op)
        for path, item in sorted(spec["paths"].items())
        for method, op in item.items()
        if method in METHODS
    ]
    guarded = [o for o in ops if o[2].get("security") and {} not in o[2]["security"]]
    admin_only = [o for o in ops if o[2].get("x-admin-only")]
    print(f"{len(ops)} routes: {len(guarded)} need sign-in, {len(admin_only)} only for admins")
    if len(guarded) < 150 or len(admin_only) < 60:
        problems.append("The description lists too few guarded routes: the marks are missing")

    status, body = call("get", "/openapi.json")
    if status != 200:
        problems.append(f"GET /openapi.json answered {status} signed out, not 200")
    else:
        served = json.loads(body)["paths"]
        shown = [f"{m.upper()} {p}" for m, p, op in admin_only if m in served.get(p, {})]
        problems += [f"/openapi.json describes the admin route {where}" for where in shown]

    for method, path, op in ops:
        url = re.sub(r"\{[^}]+\}", "1", path)
        where = f"{method.upper()} {path}"
        needs_sign_in = bool(op.get("security")) and {} not in op["security"]
        status, _ = call(method, url)
        if needs_sign_in and status != 401:
            problems.append(f"{where} answered {status} signed out, not 401")
        elif status >= 500:
            problems.append(f"{where} answered {status} signed out")
        if not needs_sign_in:
            continue
        refused = op.get("x-admin-only") or KID_LACKS & set(op.get("x-needs", []))
        if refused or method == "get":
            status, _ = call(method, url, member)
            if refused and status != 403:
                problems.append(f"{where} answered {status} to kid, not 403")
            elif not refused and (status in (401, 403) or status >= 500):
                problems.append(f"{where} answered {status} to kid")

    for p in problems:
        print(f"::error::{p}")
    print("All guards answered as they should" if not problems else f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
