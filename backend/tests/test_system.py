import logging

import httpx

from bookend import __version__, logbuffer, migrations
from bookend.config import settings

from .conftest import ROOT, client_for, sign_in
from .fake_kavita import KEY as KAVITA_KEY


def test_health_is_open(client):
    r = client.get("/api/system/health")
    assert r.status_code == 200 and r.json() == {"ok": True, "version": __version__}
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"


def test_health_stays_ok_while_audiobookshelf_is_down(app, client, abs_server):
    # Restarting Bookend wouldn't bring Audiobookshelf back, so Docker isn't told
    # Bookend is unhealthy; System > Status says Audiobookshelf doesn't answer.
    abs_server.down = True
    app.state.health.forget()
    r = client.get("/api/system/health")
    assert r.status_code == 200 and r.json() == {"ok": True, "version": __version__}
    abs_server.down = False
    c = sign_in(app, ROOT)
    abs_server.down = True
    assert c.get("/api/system/status").json()["audiobookshelf"]["reachable"] is False


def test_health_is_ok_with_no_audiobookshelf_at_all(app, client, monkeypatch):
    # A new install before it's set up: nothing answers at the Audiobookshelf address.
    from bookend.services import status

    monkeypatch.setattr(status.settings, "abs_url", "http://127.0.0.1:9")
    app.state.health.forget()
    assert client.get("/api/system/health").json() == {"ok": True, "version": __version__}


def test_health_fails_when_the_database_does_not_answer(app, client, monkeypatch):
    from bookend.services import status

    monkeypatch.setattr(status, "database_answers", lambda db=None: False)
    app.state.health.forget()
    r = client.get("/api/system/health")
    assert r.status_code == 503 and r.json() == {"ok": False, "version": __version__}
    # The answer is kept a few seconds, so the open address can't keep the database busy.
    monkeypatch.setattr(status, "database_answers", lambda db=None: True)
    assert client.get("/api/system/health").status_code == 503
    app.state.health.forget()
    assert client.get("/api/system/health").json()["ok"] is True


def test_status_shows_audiobookshelf(app, abs_server):
    c = sign_in(app, ROOT)
    r = c.get("/api/system/status").json()
    assert r["app"] == "Bookend" and r["version"] == __version__
    assert r["audiobookshelf"] == {"reachable": True, "version": "2.38.0", "error": None}
    assert r["ok"] is True and r["database"]["reachable"] is True
    assert r["database"]["size"] > 0 and r["database"]["schema_version"] == migrations.LATEST
    assert r["backups"] == {"last": None, "count": 0, "daily": True, "keep": 7}
    assert r["updates"]["enabled"] is True and r["updates"]["newer"] is False
    assert r["server"]["runtime"].startswith("Python 3.")
    assert r["server"]["data_folder"] == str(settings.data_dir.resolve())
    assert r["server"]["disk"]["total"] >= r["server"]["disk"]["free"] > 0
    abs_server.down = True
    r = c.get("/api/system/status").json()
    assert r["audiobookshelf"]["reachable"] is False and r["ok"] is False
    assert "Can't reach Audiobookshelf" in r["audiobookshelf"]["error"]


def test_status_checks_kavita_and_bindarr_once_set_up(app, root, kavita_server, monkeypatch):
    r = root.get("/api/system/status").json()
    assert r["kavita"] == {"set_up": False, "reachable": None, "detail": "Not set up."}
    assert r["bindarr"]["set_up"] is False and r["ok"] is True
    assert root.put("/api/admin/connections/kavita", json={"key": KAVITA_KEY}).status_code == 200
    r = root.get("/api/system/status").json()
    assert r["kavita"] == {
        "set_up": True,
        "reachable": True,
        "detail": "Works. Comics libraries: Comics, Manga.",
    }
    # A set-up server that stops answering fails the check, and so the whole status.
    kavita_server.down = True
    r = root.get("/api/system/status").json()
    assert r["kavita"]["set_up"] is True and r["kavita"]["reachable"] is False and r["ok"] is False
    kavita_server.down = False

    monkeypatch.setattr(settings, "bindarr_url", "http://bindarr.test")
    app.state.bindarr_transport = httpx.MockTransport(
        lambda request: (
            httpx.Response(200, json=[{"id": 1, "name": "Prize winners"}])
            if request.headers.get("x-api-key") == "not-a-real-key"
            else httpx.Response(401)
        )
    )
    # Plainly made up, so the secrets check (gitleaks) doesn't take it for a key.
    assert root.put("/api/admin/connections/bindarr", json={"key": "not-a-real-key"}).status_code == 200
    r = root.get("/api/system/status").json()
    assert r["bindarr"] == {"set_up": True, "reachable": True, "detail": "Works. Lists: Prize winners."}
    app.state.bindarr_transport = httpx.MockTransport(lambda request: httpx.Response(401))
    r = root.get("/api/system/status").json()
    assert r["bindarr"]["reachable"] is False and "turned this key down" in r["bindarr"]["detail"]
    assert r["ok"] is False


def test_status_lists_navidrome_google_books_and_mail(app, root, navidrome_server, monkeypatch):
    from bookend.services import rating_lookups

    from .fake_navidrome import PASSWORD, URL, USER
    from .test_kindle import GMAIL

    r = root.get("/api/system/status").json()
    assert r["navidrome"] == {"set_up": False, "reachable": None, "detail": "Not set up."}
    assert r["google_books"] == {"set_up": False, "ok": False, "checked_at": None, "detail": "Not set up."}
    assert r["mail"] == {"set_up": False} and r["ok"] is True

    body = {"url": URL, "username": USER, "password": PASSWORD}
    assert root.put("/api/admin/connections/navidrome", json=body).status_code == 200
    google = httpx.MockTransport(lambda request: httpx.Response(200, json={"totalItems": 0}))
    monkeypatch.setattr(rating_lookups, "google_transport", google)
    assert root.put("/api/admin/connections/google_books", json={"key": "google-key-123"}).status_code == 200
    assert root.put("/api/admin/mail", json=GMAIL).status_code == 200
    r = root.get("/api/system/status").json()
    assert r["navidrome"] == {"set_up": True, "reachable": True, "detail": "Navidrome 0.66.0"}
    assert r["google_books"]["set_up"] is True and r["google_books"]["ok"] is True
    assert r["mail"] == {"set_up": True} and r["ok"] is True
    # Never the key, the password or the mail account.
    text = str(r)
    assert "google-key-123" not in text and PASSWORD not in text and GMAIL["smtp_password"] not in text

    # A set-up Navidrome that stops answering fails the check, and so the whole status.
    navidrome_server.down = True
    r = root.get("/api/system/status").json()
    assert r["navidrome"]["reachable"] is False and r["ok"] is False
    navidrome_server.down = False
    # Google Books shows its last check: a key that stopped working is a problem too.
    monkeypatch.setattr(
        rating_lookups, "google_transport", httpx.MockTransport(lambda request: httpx.Response(403))
    )
    root.post("/api/admin/connections/google_books/check")
    r = root.get("/api/system/status").json()
    assert r["google_books"]["set_up"] is True and r["google_books"]["ok"] is False and r["ok"] is False


def test_people_who_are_not_admins_see_only_audiobookshelf(app, kid):
    r = kid.get("/api/system/status").json()
    assert set(r) == {"app", "version", "audiobookshelf"}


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


def test_restart_and_shut_down_are_for_admins_and_logged(app, root, kid, monkeypatch, caplog):
    from bookend.api import system

    asked = []
    monkeypatch.setattr(system, "schedule_stop", lambda again: asked.append(again))
    for path in ("/api/system/lifecycle", "/api/system/restart", "/api/system/shutdown"):
        r = kid.get(path) if path.endswith("lifecycle") else kid.post(path)
        assert r.status_code == 403, path
        assert (
            client_for(app).request("GET" if path.endswith("lifecycle") else "POST", path).status_code == 401
        )
    assert asked == []

    # Started by main.run (which attaches its web server): Restart everywhere,
    # Shut down only outside a container (B1.4).
    from bookend.services import stopping

    monkeypatch.setattr(stopping, "_server", object())
    monkeypatch.setattr(system, "in_container", lambda: True)
    r = root.get("/api/system/lifecycle").json()
    assert r["in_container"] is True and r["can_restart"] is True and r["can_shut_down"] is False
    assert r["playing_now"] == 0 and r["started"] == system.STARTED
    monkeypatch.setattr(system, "in_container", lambda: False)
    r = root.get("/api/system/lifecycle").json()
    assert r["can_restart"] is True and r["can_shut_down"] is True
    # Started some other way, nothing would start it again: no Restart.
    monkeypatch.setattr(stopping, "_server", None)
    assert root.get("/api/system/lifecycle").json()["can_restart"] is False

    with caplog.at_level(logging.WARNING, logger="bookend.api.system"):
        assert root.post("/api/system/restart").json() == {"stopping": True, "started": system.STARTED}
        assert root.post("/api/system/shutdown").json()["stopping"] is True
    assert asked == [True, False]
    said = [r.getMessage() for r in caplog.records if r.name == "bookend.api.system"]
    assert said == ["Robin asked Bookend to restart", "Robin asked Bookend to shut down"]


def test_stopping_waits_then_stops_the_web_server(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from bookend.api import system
    from bookend.services import stopping

    server = SimpleNamespace(should_exit=False)
    stopping.attach(server)
    try:
        monkeypatch.setattr(system, "STOP_DELAY_SECONDS", 0)
        asyncio.run(system._stop_soon(False))
        assert server.should_exit is True and stopping.start_again() is False
        asyncio.run(system._stop_soon(True))
        assert stopping.start_again() is True
    finally:
        stopping.forget()

    # Not started by main.run: stopped the way Ctrl+C would.
    sent = []
    monkeypatch.setattr(stopping, "send_stop", lambda: sent.append(True))
    stopping.ask(False)
    assert sent == [True]


def test_run_starts_bookend_again_in_the_same_process(monkeypatch):
    import sys

    import uvicorn

    from bookend import main
    from bookend.services import stopping

    class FakeServer:
        def __init__(self, config):
            self.started = False
            self.should_exit = False

        def run(self):
            self.started = True
            stopping.ask(wanted["again"])  # what the account menu asked
            assert self.should_exit

    monkeypatch.setattr(uvicorn, "Server", FakeServer)
    monkeypatch.setattr(uvicorn, "Config", lambda app, **kw: kw)
    monkeypatch.setattr(main, "create_app", lambda: None)
    started = []
    real_start_again = main.start_again
    monkeypatch.setattr(main, "start_again", lambda: started.append(True))
    try:
        wanted = {"again": False}
        main.serve()  # Shut down: serving ends, nothing starts again
        assert started == []
        wanted["again"] = True
        main.serve()
        assert started == [True]
    finally:
        stopping.forget()

    # Starting again runs the same Python with Bookend's own command.
    called = []
    monkeypatch.setattr(main.engine, "dispose", lambda: called.append("dispose"))
    monkeypatch.setattr(main.logging, "shutdown", lambda: called.append("logs"))
    real_start_again(execv=lambda exe, args: called.append((exe, args)))
    assert called == ["dispose", "logs", (sys.executable, [sys.executable, *main.AGAIN])]


def test_lifecycle_counts_people_playing_now(app, root, kid):
    from .fake_library import PHM

    def playing():
        return root.get("/api/system/lifecycle").json()["playing_now"]

    body = {"mime_types": ["audio/mpeg"], "can_play_hls": True}
    sid = root.post(f"/api/items/{PHM}/play", json=body).json()["session_id"]
    assert playing() == 1
    place = {"current_time": 15000, "time_listened": 15, "duration": 58000}
    assert root.post(f"/api/play/{sid}/save", json=place).json() == {"open": True}
    assert playing() == 1  # the same person, still one
    kid_sid = kid.post(f"/api/items/{PHM}/play", json=body).json()["session_id"]
    assert playing() == 2
    assert root.post(f"/api/play/{sid}/close", json=place).json() == {"closed": True}
    assert playing() == 1
    assert kid.post(f"/api/play/{kid_sid}/close", json=place).status_code == 200
    assert playing() == 0


def test_playing_now_forgets_what_went_quiet():
    from bookend.services import listening

    listening.forget_all()
    listening.heard(1, "music", now=1000)
    listening.heard(2, "play-1", now=1000)
    listening.heard(2, "music", now=1100)
    assert listening.people_now(now=1100) == 2
    assert listening.people_now(now=1000 + listening.WINDOW_SECONDS + 1) == 1
    listening.stopped(2, "music")
    assert listening.people_now(now=1100) == 0
