import httpx
import pytest

from bookend.services.abs import AbsAuthError, AbsClient, AbsError, jwt_expiry

from .fake_abs import _jwt


def test_reads_when_a_key_runs_out():
    assert jwt_expiry(_jwt(1_900_000_000, 1)) == 1_900_000_000
    assert jwt_expiry("not-a-jwt") is None
    assert jwt_expiry(None) is None
    assert jwt_expiry("a.bm90IGpzb24.c") is None


def _client(handler) -> AbsClient:
    return AbsClient("http://abs.test/", access_token="secret-key", transport=httpx.MockTransport(handler))


def test_errors_are_plain_and_never_carry_the_key():
    with _client(lambda r: httpx.Response(500, text="boom secret-key")) as c:
        with pytest.raises(AbsError) as e:
            c.get("/api/me")
    assert str(e.value) == "Audiobookshelf answered 500."
    with _client(lambda r: httpx.Response(401)) as c, pytest.raises(AbsAuthError):
        c.get("/api/me")
    with _client(lambda r: httpx.Response(200, text="<html>")) as c, pytest.raises(AbsError) as e:
        c.get("/api/me")
    assert "isn't JSON" in str(e.value)


def test_sends_the_key_as_a_header():
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(200, json={"id": "u1", "username": "a", "type": "user"})

    with _client(handler) as c:
        assert c.me()["username"] == "a"
    assert seen["authorization"] == "Bearer secret-key"


def test_needs_an_address():
    with pytest.raises(AbsError):
        AbsClient("")
