"""A fresh install still asks for sign-in after a restart
(security-and-quality-pass.md).

Bookend is started for real, the way the container starts it
(bookend.main.run), three times on one data folder, with the tests' stand-in
Audiobookshelf on a real port. Before anyone signs in, every start is a fresh
install: signed out, every guarded route says 401, and only an Audiobookshelf
admin may sign in first. After the admin has signed in and Bookend starts
again, signed out still means 401; only the admin's own key gets in.
"""

from __future__ import annotations

import http.server
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from .fake_abs import FakeAbs

ROBIN = {"username": "Robin", "password": "root password 1", "device": "Restart test", "want_token": True}
KID = {"username": "kid", "password": "kid password 1", "device": "Restart test"}
GUARDED = ("/api/collections", "/api/admin/users", "/api/me/kindle")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def abs_url():
    """The stand-in Audiobookshelf (tests/fake_abs.py) behind a real port."""
    fake = FakeAbs()

    class Handler(http.server.BaseHTTPRequestHandler):
        def answer(self) -> None:
            size = int(self.headers.get("content-length") or 0)
            request = httpx.Request(
                self.command,
                f"http://{self.headers.get('host')}{self.path}",
                headers=dict(self.headers.items()),
                content=self.rfile.read(size) if size else b"",
            )
            response = fake.handle(request)
            body = response.read()
            self.send_response(response.status_code)
            for name, value in response.headers.items():
                if name.lower() not in (
                    "content-length",
                    "transfer-encoding",
                    "connection",
                    "content-encoding",
                ):
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = answer

        def log_message(self, *args) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


class RealBookend:
    def __init__(self, folder: Path, abs_url: str):
        self.data = folder / "data"
        self.data.mkdir()
        self.log = folder / "bookend.log"
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.abs_url = abs_url
        self.process: subprocess.Popen | None = None

    def start(self) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("BOOKEND_")}
        env.update(
            BOOKEND_DATA_DIR=str(self.data),
            BOOKEND_HOST="127.0.0.1",
            BOOKEND_PORT=str(self.port),
            BOOKEND_ABS_URL=self.abs_url,
            BOOKEND_KAVITA_URL="http://127.0.0.1:9",
        )
        with self.log.open("ab") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-c", "from bookend.main import run; run()"],
                env=env,
                cwd=self.data,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        until = time.monotonic() + 60
        while time.monotonic() < until:
            assert self.process.poll() is None, "Bookend stopped:\n" + self.log_tail()
            try:
                if httpx.get(f"{self.url}/api/system/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
        raise AssertionError("Bookend didn't start:\n" + self.log_tail())

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)

    def restart(self) -> None:
        self.stop()
        self.start()

    def log_tail(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")[-3000:] if self.log.exists() else ""


@pytest.fixture
def bookend(tmp_path, abs_url):
    real = RealBookend(tmp_path, abs_url)
    yield real
    real.stop()


def _signed_out(bookend: RealBookend) -> dict:
    """What someone who never signed in gets: the sign-in status, and every
    guarded route's answer."""
    with httpx.Client(base_url=bookend.url, timeout=10) as c:
        status = c.get("/api/auth/status").json()
        return {
            "user": status["user"],
            "first_run": status["first_run"],
            **{p: c.get(p).status_code for p in GUARDED},
        }


def test_a_fresh_install_still_asks_for_sign_in_after_a_restart(bookend):
    bookend.start()
    fresh = {"user": None, "first_run": True, **dict.fromkeys(GUARDED, 401)}
    assert _signed_out(bookend) == fresh

    bookend.restart()
    assert _signed_out(bookend) == fresh
    # Still a fresh install: only an Audiobookshelf admin may sign in first.
    with httpx.Client(base_url=bookend.url, timeout=10) as c:
        r = c.post("/api/auth/login", json=KID)
        assert r.status_code == 403 and "isn't set up yet" in r.json()["detail"]

    with httpx.Client(base_url=bookend.url, timeout=10) as c:
        r = c.post("/api/auth/login", json=ROBIN)
        assert r.status_code == 200, r.text
        token = r.json()["token"]

    bookend.restart()
    assert _signed_out(bookend) == {"user": None, "first_run": False, **dict.fromkeys(GUARDED, 401)}
    with httpx.Client(base_url=bookend.url, timeout=10, headers={"Authorization": f"Bearer {token}"}) as c:
        assert c.get("/api/auth/status").json()["user"]["username"] == "Robin"
        assert c.get("/api/collections").status_code == 200
