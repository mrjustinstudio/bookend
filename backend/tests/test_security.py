"""The security review's fixes (Dec 10 2026): page rules, cross-site changes,
re-checking people with Audiobookshelf, the phone's page pass, audio-only
audio routes and the root account."""

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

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
    # No inline styles: React sets styles through the DOM, and the reader puts
    # a book's own <style> blocks back as blob: style sheets (foliate/restyle.js).
    assert rules["style-src"] == "'self' blob:"
    assert "unsafe" not in PAGE_POLICY


def _style_hashes(policy: str) -> list[str]:
    rules = dict(part.split(" ", 1) for part in policy.split("; "))
    assert rules["style-src"].startswith("'self' blob:")
    assert "unsafe" not in policy
    return re.findall(r"'sha256-([^']+)'", rules["style-src"])


@pytest.mark.parametrize("path", ["/privacy", "/docs"])
def test_the_servers_own_pages_allow_only_their_own_style(client, path):
    import base64
    import hashlib

    r = client.get(path)
    assert r.status_code == 200
    blocks = re.findall(r"<style>(.*?)</style>", r.text, re.S)
    assert len(blocks) == 1 and ' style="' not in r.text
    want = base64.b64encode(hashlib.sha256(blocks[0].encode()).digest()).decode()
    assert _style_hashes(r.headers["content-security-policy"]) == [want]


def test_the_web_app_has_no_inline_styles():
    """The built page and Bookend's own scripts write no <style> block or
    style attribute the page rules would refuse."""
    static = Path(__file__).resolve().parents[1] / "bookend" / "static"
    index = static / "index.html"
    if not index.exists():
        pytest.skip("the website isn't built here")
    page = index.read_text(encoding="utf-8")
    assert "<style" not in page and " style=" not in page


def test_home_screen_manifest_is_served_as_one():
    import mimetypes

    import bookend.main  # noqa: F401  (registers the type)

    assert mimetypes.guess_type("manifest.webmanifest")[0] == "application/manifest+json"


def test_the_open_api_docs_describe_only_the_public_routes(client):
    # /docs and /openapi.json describe the routes other apps may use (the same
    # as docs/openapi.json, already public); never the admin ones, and never
    # FastAPI's own full description with its scripts from elsewhere.
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    assert not [p for p in spec.json()["paths"] if p.startswith("/api/admin")]
    page = client.get("/docs").text
    assert "/api/admin" not in page
    assert "swagger" not in page.lower() and "<script" not in page
    assert client.get("/redoc").status_code in (404, 200)  # 200 only as the web app's own page
    assert "redoc" not in client.get("/redoc").text.lower()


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


# ---------- The release workflow (as in The Vault) ----------

TOP = Path(__file__).resolve().parents[2]


def test_errors_that_go_out_in_answers_hold_only_bookends_own_sentences():
    # CodeQL's stack-trace-exposure findings were reviewed on this: str() of these errors goes
    # out in answers (System > Status, automatic collections), so each must be raised with one
    # of Bookend's own sentences, tr(...), never a library's exception text.
    names = {"AbsError", "AbsAuthError", "AbsBusyError", "BindarrError"}
    seen, wrong = 0, []
    for path in sorted((TOP / "backend" / "bookend").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)):
                continue
            func = node.exc.func
            if (func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)) not in names:
                continue
            seen += 1
            first = node.exc.args[0] if node.exc.args else None
            if not (isinstance(first, ast.Call) and getattr(first.func, "id", None) == "tr"):
                wrong.append(f"{path.name}:{node.lineno}")
    assert seen > 20 and wrong == []
    from bookend.services import connections

    for kind in connections.NEEDED:
        assert str(connections.NotConnected(kind)) == connections.NEEDED[kind]


def _codeql_check(tmp_path, source: str) -> str:
    (tmp_path / "codeql-results").mkdir()
    (tmp_path / "app.py").write_text(source, encoding="utf-8")
    line = source.splitlines().index("x = 1") + 1
    finding = {
        "ruleId": "py/path-injection",
        "message": {"text": "a finding"},
        "locations": [
            {"physicalLocation": {"artifactLocation": {"uri": "app.py"}, "region": {"startLine": line}}}
        ],
    }
    sarif = {"runs": [{"results": [finding]}]}
    (tmp_path / "codeql-results" / "python.sarif").write_text(json.dumps(sarif), encoding="utf-8")
    script = TOP / ".github" / "scripts" / "codeql_check.py"
    done = subprocess.run(  # noqa: S603 - this repository's own script, on a made-up finding
        [sys.executable, "-I", str(script)], cwd=tmp_path, capture_output=True, text=True
    )
    return f"{done.returncode} {done.stdout}"


def test_the_codeql_check_reads_markers_right_above_a_finding(tmp_path):
    assert _codeql_check(tmp_path, "# why\n# codeql[py/path-injection]\nx = 1\n").startswith("0 reviewed")


def test_the_codeql_check_reads_a_marker_above_a_semgrep_comment(tmp_path):
    # Semgrep's nosemgrep has to be right above the line too, so the marker can sit above it.
    source = "# why\n# codeql[py/path-injection]\n# nosemgrep: some.rule\nx = 1\n"
    assert _codeql_check(tmp_path, source).startswith("0 reviewed")


@pytest.mark.parametrize(
    "source",
    ["x = 1\n", "# codeql[py/other-rule]\nx = 1\n", "# codeql[py/path-injection]\ny = 0\nx = 1\n"],
)
def test_the_codeql_check_fails_on_a_finding_nobody_reviewed(tmp_path, source):
    assert _codeql_check(tmp_path, source).startswith("1 NEW")


def _release() -> str:
    return (TOP / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


def test_a_release_tag_makes_the_release_and_moves_tags_after_signing():
    release = _release()
    # A hyphen in the tag (v1.0.0-beta.1) makes a pre-release.
    assert 'case "$version" in *-*) final=false ;; *) final=true ;; esac' in release
    # Which tags move is decided by scripts/image_tags.py from every version tag.
    assert "python3 scripts/image_tags.py \"$version\" $(git tag -l 'v*')" in release
    assert "fetch-depth: 0" in release
    # Releases queue, so each one sees the tags of the one before it.
    assert "  group: ${{ github.workflow }}\n  cancel-in-progress: false" in release
    # Image tags have no "v": the git tag name is used only for the GitHub release.
    for line in release.splitlines():
        if "${IMAGE}:" in line or "image }}:" in line:
            assert "GITHUB_REF_NAME" not in line and "github.ref_name" not in line, line
    # The other tags move in one step, after the signature, to the signed digest.
    lines = [line.strip() for line in release.splitlines()]
    moved = [i for i, line in enumerate(lines) if '--tag "${IMAGE}:${tag}"' in line]
    assert len(moved) == 1
    assert lines.index("- name: Sign the image") < lines.index("- name: Move the other tags") < moved[0]
    assert 'docker buildx imagetools create --tag "${IMAGE}:${tag}" "${IMAGE}@${DIGEST}"' in release
    assert not any(':latest"' in line for line in lines)
    # The workflow makes the GitHub release itself, marked to match, after every test.
    assert "github-release:" in release and "needs: [check, manifest]" in release
    assert "needs: [check, test]" in release and "uses: ./.github/workflows/test.yml" in release
    assert "flags=(--latest --prerelease=false)" in release
    assert "flags=(--prerelease --latest=false)" in release
    assert "flags=(--latest=false --prerelease=false)" in release
    assert "--notes-file notes.md" in release and "CHANGELOG.md" in release


def _image_tags():
    import importlib.util

    spec = importlib.util.spec_from_file_location("image_tags", TOP / "scripts" / "image_tags.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.tags


@pytest.mark.parametrize(
    ("version", "released", "expected"),
    [
        # The first stable, and the first release of all (the git tag keeps its v).
        ("1.0.0", ["v0.9.0", "v1.0.0-beta.1", "v1.0.0"], ["1.0.0", "1.0", "1", "latest", "beta"]),
        ("v0.9.0", ["v0.9.0"], ["0.9.0", "0.9", "0", "latest", "beta"]),
        # A beta moves only :beta.
        ("1.1.0-beta.1", ["v0.9.0", "v1.0.0"], ["1.1.0-beta.1", "beta"]),
        ("1.1.0-beta.10", ["v1.1.0-beta.9", "v1.1.0-beta.2"], ["1.1.0-beta.10", "beta"]),
        # A stable after its own betas takes :beta back.
        ("1.1.0", ["v1.0.0", "v1.1.0-beta.1", "v1.1.0-beta.2"], ["1.1.0", "1.1", "1", "latest", "beta"]),
        # An older fix moves nothing a newer release holds.
        ("0.9.1", ["v0.9.0", "v1.0.0"], ["0.9.1", "0.9", "0"]),
        ("1.0.1", ["v1.0.0", "v1.1.0"], ["1.0.1", "1.0"]),
        ("1.1.1", ["v1.1.0", "v1.2.0-beta.1"], ["1.1.1", "1.1", "1", "latest"]),
        # An old beta after a newer stable leaves :beta where it is.
        ("1.0.0-beta.3", ["v1.0.0"], ["1.0.0-beta.3"]),
        # Tags that aren't versions are ignored.
        ("1.0.0", ["nightly", "v1.0.0"], ["1.0.0", "1.0", "1", "latest", "beta"]),
    ],
)
def test_which_image_tags_a_release_moves(version, released, expected):
    assert _image_tags()(version, released) == expected


def test_a_release_has_a_parts_list_and_a_signature_from_pinned_tools():
    release = _release()
    # The parts list: Docker's scanner, pinned to one exact image by digest.
    assert re.search(r"sbom: generator=docker/buildkit-syft-scanner:[\d.]+@sha256:[0-9a-f]{64}\n", release)
    assert "provenance: mode=max" in release
    # The signature: GitHub's action pinned to a full commit, signing the image's digest.
    assert re.search(r"uses: actions/attest-build-provenance@[0-9a-f]{40} # v\d", release)
    assert "subject-digest: ${{ steps.manifest.outputs.digest }}" in release
    assert "push-to-registry: true" in release
    assert "id-token: write" in release and "attestations: write" in release
    # Missing: a full release stops there; a pre-release only warns.
    assert "continue-on-error: ${{ needs.check.outputs.final != 'true' }}" in release
    # Both files go on the release when they can be read.
    assert "{{ json .SBOM }}" in release and "{{ json .Provenance }}" in release
    assert (
        'for f in "bookend-${VERSION}-provenance.json" "bookend-${VERSION}-amd64.spdx.json"'
        ' "bookend-${VERSION}-arm64.spdx.json"; do' in release
    )
    # Each parts list is one platform's own SPDX document.
    assert "'.[$p].SPDX | select(.spdxVersion != null)'" in release
    # Every other action is GitHub's or Docker's own, or Bookend's own test workflow.
    for used in re.findall(r"uses: (\S+)", release):
        assert used.split("/")[0] in {"actions", "docker", "."}, used


def test_tests_and_releases_run_on_the_same_runner_and_node():
    # A release must never meet a machine the tests didn't: one runner and one exact Node
    # everywhere, apart from test.yml's frontend-newest job, which runs on the newest runner
    # and Node 26 on purpose, so a newer machine shows up there first.
    # Read as YAML, job by job: the same in the private repository and the public one, which
    # has fewer jobs.
    import yaml

    flows = TOP / ".github" / "workflows"
    runners, nodes = set(), set()
    for name in ("test.yml", "release.yml"):
        jobs = yaml.safe_load((flows / name).read_text(encoding="utf-8"))["jobs"]
        if name == "test.yml":
            newest = jobs.pop("frontend-newest")
            assert newest["runs-on"] == "ubuntu-latest"
            assert any((step.get("with") or {}).get("check-latest") is True for step in newest["steps"])
        for job in jobs.values():
            if "uses" in job:
                continue  # release.yml runs test.yml itself, checked above
            runners.add(job["runs-on"])
            nodes |= {
                str(w["node-version"])
                for w in (s.get("with") or {} for s in job["steps"])
                if "node-version" in w
            }
    assert runners == {"ubuntu-24.04"}
    assert len(nodes) == 1 and re.fullmatch(r"\d+\.\d+\.\d+", next(iter(nodes))), nodes


def test_every_github_action_is_pinned_and_checks_run_by_themselves_only_in_public():
    # Every step's action is pinned to a full commit id, with its version in a comment, so a
    # moved tag can't change what runs. The quality and security checks run by themselves only
    # in the public repository (the private one is short of Actions minutes), and by hand
    # anywhere: every job says so in its `if:`.
    import yaml

    flows = TOP / ".github" / "workflows"
    names = sorted(p.name for p in flows.glob("*.yml"))
    assert {"quality.yml", "release.yml", "security.yml", "test.yml"} <= set(names)
    for name in names:
        text = (flows / name).read_text(encoding="utf-8")
        for line in re.findall(r"uses: (\S+.*)", text):
            if line.startswith("./"):
                continue
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d[\w.-]*", line), (name, line)
    for name in ("quality.yml", "security.yml"):
        jobs = yaml.safe_load((flows / name).read_text(encoding="utf-8"))["jobs"]
        assert jobs, name
        for job, spec in jobs.items():
            rule = " ".join(str(spec.get("if", "")).split())
            assert "github.repository == 'mrjustinstudio/bookend'" in rule, (name, job)
            assert "github.event_name == 'workflow_dispatch'" in rule, (name, job)
