import os
import shutil
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="bookend-test-")
os.environ["BOOKEND_DATA_DIR"] = _TMP
os.environ["BOOKEND_ABS_URL"] = "http://abs.test"

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from bookend import models  # noqa: E402, F401
from bookend.db import Base, engine, init_db  # noqa: E402
from bookend.main import create_app  # noqa: E402
from bookend.services import comics, pictures  # noqa: E402

from .fake_abs import FakeAbs  # noqa: E402
from .fake_kavita import FakeKavita  # noqa: E402
from .fake_navidrome import FakeNavidrome  # noqa: E402

HOME = "192.168.1.50"
ROOT = {"username": "Robin", "password": "root password 1"}
KID = {"username": "kid", "password": "kid password 1"}


@pytest.fixture(autouse=True)
def no_open_library(monkeypatch):
    """No test reaches the real Open Library (or Google Books): it has no
    books unless a test says so."""
    from bookend.services import descriptions, rating_lookups

    open_library = FakeOpenLibrary()
    monkeypatch.setattr(descriptions, "transport", httpx.MockTransport(open_library.handle))
    monkeypatch.setattr(rating_lookups, "transport", httpx.MockTransport(open_library.handle))
    monkeypatch.setattr(
        rating_lookups, "google_transport", httpx.MockTransport(lambda request: httpx.Response(503))
    )
    return open_library


def _words(text: str) -> str:
    """Letters and digits only, as Open Library's search compares titles."""
    return " ".join("".join(c for c in text.casefold() if c.isalnum() or c.isspace()).split())


class FakeOpenLibrary:
    """Open Library's search and works pages, as much as Bookend uses."""

    def __init__(self):
        self.works: dict[str, dict] = {}  # "/works/OL1W": {"title", "author_name", "description", "isbn"}
        self.asked: list[dict] = []
        self.down = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(503, text="Down for maintenance")
        params = dict(request.url.params)
        self.asked.append({"path": request.url.path, **params})
        assert request.headers["user-agent"].startswith("Bookend")
        if request.url.path == "/search.json":
            docs = []
            for key, w in self.works.items():
                if "isbn" in params:
                    hit = params["isbn"] in w.get("isbn", [])
                else:
                    hit = _words(params.get("title", "")) in _words(w["title"])
                if hit:
                    doc = {"key": key, "title": w["title"], "author_name": w.get("author_name", [])}
                    if "subject" in params.get("fields", "").split(","):
                        doc["subject"] = w.get("subject", [])
                    docs.append(doc)
            return httpx.Response(200, json={"numFound": len(docs), "docs": docs})
        if request.url.path.endswith(".json") and request.url.path[: -len(".json")] in self.works:
            w = self.works[request.url.path[: -len(".json")]]
            return httpx.Response(200, json={"title": w["title"], "description": w.get("description")})
        return httpx.Response(404, json={"error": "notfound"})


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    init_db()  # every table, and the database's version (bookend/migrations.py)
    shutil.rmtree(Path(_TMP) / "backups", ignore_errors=True)  # the last test's backups
    pictures.forget()  # people's chosen covers, kept in memory by account id
    comics._tagged_manga.drop()  # which series' tags say manga, kept a while
    comics._magazine_libraries.drop()  # which Kavita libraries hold magazines
    set_up_already()
    yield


@pytest.fixture
def brand_new():
    """A Bookend nobody has signed in to yet."""
    from bookend.db import SessionLocal

    with SessionLocal() as db:
        db.query(models.Account).delete()
        db.commit()


@pytest.fixture
def abs_server():
    return FakeAbs()


@pytest.fixture
def kavita_server():
    return FakeKavita()


@pytest.fixture
def navidrome_server():
    return FakeNavidrome()


@pytest.fixture
def app(abs_server, kavita_server, navidrome_server):
    from bookend.services import booklore, collections, everything, listening, music

    everything.forget()  # the All tab's kept lists belong to the last test's people
    collections.forget()
    music.forget()
    listening.forget_all()  # who's playing now, in memory
    booklore.forget_all()  # move-over previews and tries, in memory
    return create_app(
        abs_transport=abs_server.transport,
        kavita_transport=kavita_server.transport,
        navidrome_transport=navidrome_server.transport,
        abs_socket=abs_server.live.connect,
        match_pause=0,
        # No test reaches GitHub: "nothing released" unless a test says otherwise.
        github_transport=httpx.MockTransport(lambda request: httpx.Response(404)),
    )


def client_for(app, ip: str = HOME) -> TestClient:
    return TestClient(app, client=(ip, 50000))


@pytest.fixture
def client(app):
    with client_for(app) as c:
        yield c


def set_up_already():
    """As if Robin (Audiobookshelf's root) had signed in once before: a new
    Bookend lets only an admin sign in first (tests/test_first_run.py)."""
    from bookend.db import SessionLocal
    from bookend.services.signin import first_run

    with SessionLocal() as db:
        if first_run(db):
            db.add(models.Account(abs_user_id="u-root", username="Robin", abs_type="root"))
            db.commit()


def sign_in(app, who: dict, ip: str = HOME, **extra) -> TestClient:
    c = client_for(app, ip)
    r = c.post("/api/auth/login", json={**who, **extra})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def root(app):
    return sign_in(app, ROOT)


@pytest.fixture
def kid(app):
    return sign_in(app, KID)
