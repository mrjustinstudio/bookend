import logging

from bookend import logbuffer

from .conftest import ROOT, client_for, sign_in


def test_health_is_open(client):
    r = client.get("/api/system/health")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"


def test_unknown_api_path_is_404(client):
    assert client.get("/api/nothing-here").status_code == 404


def test_status_shows_audiobookshelf(app, abs_server):
    c = sign_in(app, ROOT)
    r = c.get("/api/system/status").json()
    assert r["app"] == "Bookend"
    assert r["audiobookshelf"] == {"reachable": True, "version": "2.38.0", "error": None}
    abs_server.down = True
    r = c.get("/api/system/status").json()
    assert r["audiobookshelf"]["reachable"] is False
    assert "Can't reach Audiobookshelf" in r["audiobookshelf"]["error"]


def test_logs_are_for_admins_and_hide_secrets(app, client):
    client_for(app).post("/api/auth/login", json={"username": "Robin", "password": "wrong wrong"})
    logging.getLogger("bookend.test").warning(
        "token=abc123secret password=hunter22 Bearer eyJhbGciOi.xyz.abc"
    )
    admin = sign_in(app, ROOT)
    r = admin.get("/api/system/logs", params={"q": "Wrong user name"})
    assert r.status_code == 200
    assert any("Wrong user name" in e["message"] for e in r.json()["entries"])
    text = str(admin.get("/api/system/logs").json()["entries"])
    assert "abc123secret" not in text and "hunter22" not in text and "eyJhbGciOi" not in text
    kid = sign_in(app, {"username": "kid", "password": "kid password 1"})
    assert kid.get("/api/system/logs").status_code == 403
    assert admin.get("/api/system/logs", params={"level": "LOUD"}).status_code == 400
    assert admin.delete("/api/system/logs").status_code == 200
    assert len(logbuffer.buffer) == 0


def test_reader_modules_are_served_as_javascript():
    import mimetypes

    import bookend.main  # noqa: F401  (adds the .mjs type)

    assert mimetypes.guess_type("pdf.worker.mjs")[0] == "text/javascript"
