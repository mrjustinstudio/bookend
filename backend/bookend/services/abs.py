"""Talking to Audiobookshelf (ABS).

Sign-in uses ABS's token flow for apps (ABS 2.26 and newer):

- ``POST /login`` with ``x-return-tokens: true`` answers with a short-lived
  access key (1 hour) and a refresh key (30 days, renewed on each use).
- ``POST /auth/refresh`` with ``x-refresh-token`` swaps the refresh key for a
  new pair.
- ``POST /logout`` with ``x-refresh-token`` ends that sign-in in ABS.

ABS counts sign-in tries per address. Every call carries the visitor's
address in ``X-Forwarded-For`` (ABS reads it), so one person's wrong
passwords can't use up everyone's tries.

Keys only travel in headers and never appear in errors or logs.
"""

from __future__ import annotations

import base64
import json
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx

from ..words import tr

log = logging.getLogger(__name__)

TIMEOUT = 20.0
# Audio is passed through piece by piece; a piece may take a while to come.
STREAM_TIMEOUT = httpx.Timeout(20.0, read=120.0)
# How long ABS's access key lasts when the key itself doesn't say.
DEFAULT_ACCESS_SECONDS = 3600


def _base_headers(access_token: str | None, client_ip: str | None) -> dict[str, str]:
    headers = {"Accept": "application/json"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    if client_ip:
        headers["X-Forwarded-For"] = client_ip
    return headers


def _check_url(url: str) -> str:
    if not url:
        raise AbsError(tr("Bookend doesn't know where Audiobookshelf is yet (BOOKEND_ABS_URL)."))
    return url.rstrip("/")


class AbsError(Exception):
    """Something went wrong talking to ABS. The message is safe to show."""

    def __init__(self, message: str, status: int | None = None, body: str = ""):
        super().__init__(message)
        self.status = status
        # ABS's own words, when it sent some (its errors are plain text).
        self.body = body


class AbsAuthError(AbsError):
    """ABS turned down the user name and password, or a key."""


class AbsBusyError(AbsError):
    """ABS has had too many sign-in tries from this address for now."""


@dataclass
class AbsLogin:
    """Who signed in, and the keys to act for them."""

    user: dict
    access_token: str
    refresh_token: str

    @property
    def access_expires_at(self) -> int:
        return jwt_expiry(self.access_token) or int(time.time()) + DEFAULT_ACCESS_SECONDS


def jwt_expiry(token: str | None) -> int | None:
    """The ``exp`` time inside a JWT, without checking its signature (only
    used to know when to ask for a new one)."""
    try:
        payload = token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        exp = data.get("exp")
        return int(exp) if exp is not None else None
    except (AttributeError, IndexError, ValueError, TypeError):
        return None


def _user_summary(user: dict) -> dict:
    """The few things Bookend keeps about an ABS user. ABS's answer also holds
    an old never-expiring key, progress and bookmarks: none of it is kept."""
    permissions = user.get("permissions") or {}
    return {
        "id": str(user.get("id") or ""),
        "username": str(user.get("username") or ""),
        "type": str(user.get("type") or "user"),
        "is_active": bool(user.get("isActive", True)),
        "can_download": bool(permissions.get("download", False)),
        # Root may always change books (ABS shows no box for it).
        "can_update": user.get("type") == "root" or bool(permissions.get("update", False)),
    }


class AbsClient:
    # What the signed-in person may see (services/limits.py), set for clients
    # made for a person; None for an admin key's client, which sees everything.
    limits: Any = None

    def __init__(
        self,
        url: str,
        *,
        access_token: str | None = None,
        client_ip: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = TIMEOUT,
    ):
        self.url = _check_url(url)
        self._http = httpx.Client(
            base_url=self.url,
            headers=_base_headers(access_token, client_ip),
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # --- plumbing ---------------------------------------------------------------

    def _call(
        self,
        method: str,
        path: str,
        *,
        json=None,
        params=None,
        headers=None,
        files=None,
        timeout: float | None = None,
    ) -> httpx.Response:
        try:
            r = self._http.request(
                method,
                path,
                json=json,
                params=params,
                headers=headers,
                files=files,
                timeout=httpx.USE_CLIENT_DEFAULT if timeout is None else timeout,
            )
        except httpx.TimeoutException as e:
            raise AbsError(tr("Audiobookshelf didn't answer in time.")) from e
        except httpx.HTTPError as e:
            log.warning("Can't reach Audiobookshelf at %s: %s", self.url, e)
            raise AbsError(tr("Can't reach Audiobookshelf.")) from e
        if r.status_code == 401:
            raise AbsAuthError(tr("Audiobookshelf turned down the sign-in."), 401)
        if r.status_code == 429:
            raise AbsBusyError(
                tr("Audiobookshelf has had too many sign-in tries from here. Try again in a few minutes."),
                429,
            )
        if r.status_code >= 400:
            raise AbsError(
                tr("Audiobookshelf answered {status}.", status=r.status_code), r.status_code, r.text[:300]
            )
        return r

    @staticmethod
    def _json(r: httpx.Response) -> Any:
        if not r.content:
            return None
        try:
            return r.json()
        except ValueError as e:
            raise AbsError(
                tr("Audiobookshelf sent something that isn't JSON (is the address right?).")
            ) from e

    def get(self, path: str, **params) -> Any:
        return self._json(self._call("GET", path, params=params or None))

    def slow(
        self, method: str, path: str, *, body: dict | None = None, timeout: float = 90.0, **params
    ) -> Any:
        """A call that makes ABS ask Audible or Audnexus first (its book
        search, Match): those take longer than ABS's own answers."""
        return self._json(self._call(method, path, json=body, params=params or None, timeout=timeout))

    def delete(self, path: str) -> Any:
        return self._json(self._call("DELETE", path))

    def patch(self, path: str, body: dict | list) -> Any:
        """PATCH, answering with ABS's JSON, or None when ABS sends plain text
        (saving progress answers "OK")."""
        r = self._call("PATCH", path, json=body)
        if r.content and "json" not in r.headers.get("content-type", ""):
            return None
        return self._json(r)

    def post(self, path: str, body: dict | None = None, *, headers: dict | None = None) -> Any:
        """POST, answering with ABS's JSON, or None when ABS sends plain text
        (its listening-session calls answer "OK")."""
        r = self._call("POST", path, json=body, headers=headers)
        if "json" not in r.headers.get("content-type", ""):
            return None
        return self._json(r)

    def post_file(self, path: str, field: str, name: str, content: bytes, kind: str) -> Any:
        """POST one file as a form upload (a cover picture), answering with ABS's JSON."""
        r = self._call("POST", path, files={field: (name, content, kind)}, timeout=60.0)
        return self._json(r) if "json" in r.headers.get("content-type", "") else None

    def get_bytes(self, path: str, *, timeout: float | None = None, **params) -> tuple[bytes, str]:
        """A picture or file: its bytes and content type."""
        r = self._call("GET", path, params=params or None, timeout=timeout)
        return r.content, r.headers.get("content-type", "application/octet-stream")

    @staticmethod
    def _login_from(data: Any) -> AbsLogin:
        user = (data or {}).get("user") if isinstance(data, dict) else None
        user = user if isinstance(user, dict) else {}
        access, refresh = user.get("accessToken"), user.get("refreshToken")
        if not access or not refresh:
            raise AbsError(
                tr("Audiobookshelf didn't send sign-in keys. Bookend needs Audiobookshelf 2.26 or newer.")
            )
        return AbsLogin(user=_user_summary(user), access_token=access, refresh_token=refresh)

    # --- sign-in ----------------------------------------------------------------

    def server_status(self) -> dict:
        """ABS's open status page: its version and whether it's set up."""
        data = self._json(self._call("GET", "/status")) or {}
        return {"version": data.get("serverVersion"), "is_init": bool(data.get("isInit"))}

    def login(self, username: str, password: str) -> AbsLogin:
        r = self._call(
            "POST",
            "/login",
            json={"username": username, "password": password},
            headers={"x-return-tokens": "true"},
        )
        return self._login_from(self._json(r))

    def refresh(self, refresh_token: str) -> AbsLogin:
        r = self._call("POST", "/auth/refresh", headers={"x-refresh-token": refresh_token})
        return self._login_from(self._json(r))

    def logout(self, refresh_token: str) -> None:
        self._call("POST", "/logout", headers={"x-refresh-token": refresh_token})

    def me(self) -> dict:
        """The signed-in user, as ABS sees them now."""
        return _user_summary(self.get("/api/me") or {})

    def change_password(self, current: str, new: str, refresh_token: str) -> AbsLogin | None:
        """Change the signed-in user's password. ABS then ends their other
        sign-ins; it hands back new keys for this one, or None when it ended
        this one too."""
        try:
            r = self._call(
                "PATCH",
                "/api/me/password",
                json={"password": current, "newPassword": new},
                headers={"x-refresh-token": refresh_token},
            )
        except AbsError as e:
            if e.status == 400:
                raise AbsAuthError(tr("Your current password isn't right."), 400) from e
            if e.status == 403:
                raise AbsError(tr("Guest accounts can't change their password."), 403) from e
            raise
        data = self._json(r)
        user = data.get("user") if isinstance(data, dict) else None
        if isinstance(user, dict) and user.get("accessToken") and user.get("refreshToken"):
            return AbsLogin(user={}, access_token=user["accessToken"], refresh_token=user["refreshToken"])
        return None


class AbsStream:
    """A file from Audiobookshelf passed through piece by piece (audio, and
    the parts of a converted stream), so Bookend never holds a whole book in
    memory. Close it when done; closing twice is fine."""

    def __init__(self, client: httpx.AsyncClient, response: httpx.Response):
        self._client = client
        self._response = response
        self._closed = False

    @classmethod
    async def open(
        cls,
        url: str,
        path: str,
        *,
        access_token: str | None,
        client_ip: str | None = None,
        headers: dict[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> AbsStream:
        url = _check_url(url)
        client = httpx.AsyncClient(
            base_url=url,
            headers=_base_headers(access_token, client_ip),
            timeout=STREAM_TIMEOUT,
            transport=transport,
            follow_redirects=False,
        )
        try:
            response = await client.send(client.build_request("GET", path, headers=headers), stream=True)
        except httpx.TimeoutException as e:
            await client.aclose()
            raise AbsError(tr("Audiobookshelf didn't answer in time.")) from e
        except httpx.HTTPError as e:
            await client.aclose()
            log.warning("Can't reach Audiobookshelf at %s: %s", url, e)
            raise AbsError(tr("Can't reach Audiobookshelf.")) from e
        return cls(client, response)

    @property
    def status(self) -> int:
        return self._response.status_code

    @property
    def headers(self) -> httpx.Headers:
        return self._response.headers

    async def chunks(self):
        try:
            if self._response.is_stream_consumed:  # already read in full (small answers)
                yield self._response.content
                return
            async for chunk in self._response.aiter_raw():
                yield chunk
        except httpx.HTTPError as e:
            log.warning("Audio from Audiobookshelf stopped early: %s", type(e).__name__)
        finally:
            await self.aclose()

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self._response.aclose()
        finally:
            await self._client.aclose()
