import pytest

from bookend.api.tv_fire import NO_FILM, fire_path

from .conftest import client_for

FILM = bytes(range(256)) * 40  # 10,240 bytes standing in for a film


@pytest.fixture
def film():
    p = fire_path("pixel")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(FILM)
    yield p
    p.unlink()


def test_a_fireplace_with_a_two_word_name(kid):
    p = fire_path("stone-cabin")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(FILM)
    try:
        r = kid.get("/api/tv/fires/stone-cabin")
        assert r.status_code == 200
        assert r.content == FILM
    finally:
        p.unlink()


def test_a_fire_film_needs_sign_in(app, film):
    with client_for(app) as c:
        assert c.get("/api/tv/fires/pixel").status_code == 401


def test_a_fire_film_comes_whole_or_in_pieces(kid, film):
    whole = kid.get("/api/tv/fires/pixel")
    assert whole.status_code == 200
    assert whole.headers["content-type"] == "video/mp4"
    assert whole.headers["accept-ranges"] == "bytes"
    assert whole.headers["cache-control"] == "private, max-age=86400"
    assert whole.content == FILM
    asked = kid.head("/api/tv/fires/pixel")
    assert asked.status_code == 200 and asked.headers["content-length"] == str(len(FILM))
    piece = kid.get("/api/tv/fires/pixel", headers={"Range": "bytes=100-199"})
    assert piece.status_code == 206
    assert piece.headers["content-range"] == f"bytes 100-199/{len(FILM)}"
    assert piece.content == FILM[100:200]
    head = kid.head("/api/tv/fires/pixel")
    assert head.status_code == 200
    assert head.headers["content-length"] == str(len(FILM))


def test_a_fireplace_with_no_film_yet(kid, film):
    r = kid.get("/api/tv/fires/campfire-2")
    assert r.status_code == 404
    assert r.json()["detail"] == NO_FILM


@pytest.mark.parametrize(
    "name",
    [
        "..%2Fbookend.db",
        "..",
        "-pixel",
        "Pixel",
        "pixel.mp4",
        "pixel%00",
        "a" * 41,
        "pixel%2F..%2F..%2Fbookend.db",
    ],
)
def test_only_plain_film_names(kid, film, name):
    r = kid.get(f"/api/tv/fires/{name}")
    assert r.status_code == 404
