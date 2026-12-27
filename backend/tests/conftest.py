import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="bookend-test-")
os.environ["BOOKEND_DATA_DIR"] = _TMP
os.environ["BOOKEND_ABS_URL"] = "http://abs.test"

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from bookend import models  # noqa: E402, F401
from bookend.db import Base, engine  # noqa: E402
from bookend.main import create_app  # noqa: E402
from bookend.services import pictures  # noqa: E402

from .fake_abs import FakeAbs  # noqa: E402
from .fake_kavita import FakeKavita  # noqa: E402

HOME = "192.168.1.50"
ROOT = {"username": "Robin", "password": "root password 1"}
KID = {"username": "kid", "password": "kid password 1"}


@pytest.fixture(autouse=True)
def no_open_library(monkeypatch):
    """No test reaches the real Open Library: it has no books unless a test says so."""
    from bookend.services import descriptions

    open_library = FakeOpenLibrary()
    monkeypatch.setattr(descriptions, "transport", httpx.MockTransport(open_library.handle))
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
                    docs.append({"key": key, "title": w["title"], "author_name": w.get("author_name", [])})
            return httpx.Response(200, json={"numFound": len(docs), "docs": docs})
        if request.url.path.endswith(".json") and request.url.path[: -len(".json")] in self.works:
            w = self.works[request.url.path[: -len(".json")]]
            return httpx.Response(200, json={"title": w["title"], "description": w.get("description")})
        return httpx.Response(404, json={"error": "notfound"})


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    pictures.forget()  # people's chosen covers, kept in memory by account id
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
def app(abs_server, kavita_server):
    from bookend.services import collections, everything

    everything.forget()  # the All tab's kept lists belong to the last test's people
    collections.forget()
    return create_app(
        abs_transport=abs_server.transport,
        kavita_transport=kavita_server.transport,
        abs_socket=abs_server.live.connect,
        match_pause=0,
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
