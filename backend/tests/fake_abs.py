"""A stand-in for Audiobookshelf's sign-in API, enough for Bookend's tests.

It hands out JWT-shaped access keys (so Bookend can read when they run out)
and rotating refresh keys, like ABS 2.26+ does, and records what it was sent.
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import json
import time

import httpx

from .fake_library import FakeLibrary


def _jwt(exp: int, n: int) -> str:
    def part(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    return f"{part({'alg': 'HS256'})}.{part({'exp': exp, 'n': n})}.sig{n}"


class FakeAbs:
    def __init__(self):
        self.users = {
            "robin": {"id": "u-root", "username": "Robin", "type": "root", "password": "root password 1"},
            "kid": {"id": "u-kid", "username": "kid", "type": "user", "password": "kid password 1"},
            "guest": {"id": "u-guest", "username": "guest", "type": "guest", "password": "guest password"},
        }
        self.can_download = {"u-root": True, "u-kid": False, "u-guest": False}
        self.active = {"u-root": True, "u-kid": True, "u-guest": True}
        self.access: dict[str, str] = {}  # access key -> user id
        self.refresh: dict[str, str] = {}  # refresh key -> user id
        self.access_lifetime = 3600
        self.version = "2.38.0"
        self.down = False
        self.busy = False
        self.old_server = False  # before 2.26: no keys in the answer
        self.end_all_on_password_change = False
        self.calls: list[tuple[str, str, dict]] = []
        self.bookmarks: dict[str, list[dict]] = {}  # user id -> ABS bookmark objects
        self._n = itertools.count(1)
        self.library = FakeLibrary()
        self.transport = httpx.MockTransport(self.handle)
        self.live = FakeLive(self)

    # --- helpers for tests ------------------------------------------------------

    def by_id(self, user_id: str) -> dict:
        return next(u for u in self.users.values() if u["id"] == user_id)

    def calls_to(self, path: str) -> list[dict]:
        return [headers for (method, p, headers) in self.calls if p == path]

    def api_key(self, user_id: str) -> str:
        """A key like the ones ABS's API Keys page makes, acting as this user."""
        n = next(self._n)
        key = _jwt(int(time.time()) + 365 * 86400, n)
        self.access[key] = user_id
        return key

    def revoke_all(self, user_id: str) -> None:
        self.access = {k: v for k, v in self.access.items() if v != user_id}
        self.refresh = {k: v for k, v in self.refresh.items() if v != user_id}

    # --- the fake ---------------------------------------------------------------

    def _keys(self, user_id: str) -> tuple[str, str]:
        n = next(self._n)
        access = _jwt(int(time.time()) + self.access_lifetime, n)
        refresh = f"refresh-{n}"
        self.access[access] = user_id
        self.refresh[refresh] = user_id
        return access, refresh

    def _user_json(self, user_id: str, access: str | None = None, refresh: str | None = None) -> dict:
        u = self.by_id(user_id)
        return {
            "id": u["id"],
            "username": u["username"],
            "type": u["type"],
            "token": "old-never-expiring-key",
            "isActive": self.active[user_id],
            "permissions": {
                "download": self.can_download[user_id],
                "update": bool(self.library.can_update.get(user_id)),
            },
            "mediaProgress": [],
            "bookmarks": [dict(b) for b in self.bookmarks.get(user_id, [])],
            "accessToken": access,
            "refreshToken": refresh,
        }

    def _signed_in(self, request: httpx.Request) -> str | None:
        header = request.headers.get("authorization", "")
        key = header[7:] if header.startswith("Bearer ") else ""
        user_id = self.access.get(key)
        if user_id is None or not self.active.get(user_id, False):  # ABS refuses turned-off users
            return None
        exp = json.loads(base64.urlsafe_b64decode(key.split(".")[1] + "=="))["exp"]
        return user_id if exp > time.time() else None

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        path = request.url.path
        self.calls.append((request.method, path, dict(request.headers)))
        if self.busy and path in ("/login", "/auth/refresh"):
            return httpx.Response(429, text="Too many requests")

        if request.method == "GET" and path == "/status":
            return httpx.Response(
                200, json={"app": "audiobookshelf", "serverVersion": self.version, "isInit": True}
            )

        if request.method == "POST" and path == "/login":
            body = json.loads(request.content or b"{}")
            u = self.users.get(str(body.get("username", "")).lower())
            if u is None or u["password"] != body.get("password") or not self.active[u["id"]]:
                return httpx.Response(401, text="Unauthorized")
            if self.old_server:
                return httpx.Response(200, json={"user": self._user_json(u["id"])})
            access, refresh = self._keys(u["id"])
            wants = request.headers.get("x-return-tokens") == "true"
            return httpx.Response(
                200, json={"user": self._user_json(u["id"], access, refresh if wants else None)}
            )

        if request.method == "POST" and path == "/auth/refresh":
            old = request.headers.get("x-refresh-token", "")
            user_id = self.refresh.pop(old, None)
            if user_id is None or not self.active.get(user_id, False):
                return httpx.Response(401, json={"error": "Invalid refresh token"})
            access, refresh = self._keys(user_id)
            return httpx.Response(200, json={"user": self._user_json(user_id, access, refresh)})

        if request.method == "POST" and path == "/logout":
            self.refresh.pop(request.headers.get("x-refresh-token", ""), None)
            return httpx.Response(200, json={})

        if request.method == "GET" and path.startswith("/hls/"):
            return self.library.hls(request)

        user_id = self._signed_in(request)
        if user_id is None:
            return httpx.Response(401, text="Unauthorized")

        if request.method == "GET" and path == "/api/me":
            return httpx.Response(200, json=self._user_json(user_id))

        if request.method == "PATCH" and path == "/api/me/password":
            body = json.loads(request.content or b"{}")
            u = self.by_id(user_id)
            if u["type"] == "guest":
                return httpx.Response(403)
            if body.get("password") != u["password"]:
                return httpx.Response(400, text="Invalid password")
            u["password"] = body["newPassword"]
            self.revoke_all(user_id)
            if self.end_all_on_password_change:
                return httpx.Response(200)
            access, refresh = self._keys(user_id)
            return httpx.Response(
                200, json={"success": True, "user": {"accessToken": access, "refreshToken": refresh}}
            )

        if path == "/api/users" or path.startswith("/api/users/"):
            return self._users_api(request, user_id)

        if path.startswith("/api/me/item/") and "/bookmark" in path:
            return self._bookmarks_api(request, user_id)

        return self.library.handle(request, user_id)

    # --- bookmarks, as ABS's MeController does them --------------------------------

    def _bookmarks_api(self, request: httpx.Request, user_id: str) -> httpx.Response:
        parts = request.url.path.strip("/").split("/")  # api me item <id> bookmark [time]
        item_id = parts[3]
        if item_id not in self.library.items:
            return httpx.Response(404)
        mine = self.bookmarks.setdefault(user_id, [])
        if request.method == "DELETE" and len(parts) == 6:
            try:
                at = float(parts[5])
            except ValueError:
                return httpx.Response(500)
            if not any(b["libraryItemId"] == item_id and b["time"] == at for b in mine):
                return httpx.Response(404, text="Bookmark not found")
            self.bookmarks[user_id] = [
                b for b in mine if not (b["libraryItemId"] == item_id and b["time"] == at)
            ]
            return httpx.Response(200)
        if len(parts) != 5 or request.method not in ("POST", "PATCH"):
            return httpx.Response(404)
        body = json.loads(request.content or b"{}")
        at, title = body.get("time"), body.get("title")
        if not isinstance(at, (int, float)):
            return httpx.Response(400, text="Invalid time")
        if not title or not isinstance(title, str):
            return httpx.Response(400, text="Invalid title")
        same = next((b for b in mine if b["libraryItemId"] == item_id and b["time"] == at), None)
        if request.method == "PATCH":
            if same is None:
                return httpx.Response(404)
            same["title"] = title
            return httpx.Response(200, json=same)
        if same is not None:
            same["title"] = title
            return httpx.Response(200, json=same)
        made = {"libraryItemId": item_id, "title": title, "time": at, "createdAt": int(time.time() * 1000)}
        mine.append(made)
        return httpx.Response(200, json=made)

    # --- ABS's user admin, as v2.38 does it ---------------------------------------

    def _admin_json(self, u: dict) -> dict:
        allowed = self.library.access.get(u["id"])
        return {
            "id": u["id"],
            "username": u["username"],
            "type": u["type"],
            "token": f"legacy-key-{u['id']}",  # a live credential in real ABS
            "isActive": self.active[u["id"]],
            "lastSeen": 1765400000000,
            "createdAt": 1765000000000,
            "permissions": {"download": self.can_download[u["id"]], "accessAllLibraries": allowed is None},
            "librariesAccessible": list(allowed or []),
        }

    def _users_api(self, request: httpx.Request, caller_id: str) -> httpx.Response:
        caller = self.by_id(caller_id)
        if caller["type"] not in ("root", "admin"):
            return httpx.Response(403, text="Forbidden")
        method, parts = request.method, request.url.path.strip("/").split("/")
        body = json.loads(request.content or b"{}") if request.content else {}
        if len(parts) == 2 and method == "GET":
            return httpx.Response(200, json={"users": [self._admin_json(u) for u in self.users.values()]})
        if len(parts) == 2 and method == "POST":
            if not isinstance(body.get("username"), str) or not isinstance(body.get("password"), str):
                return httpx.Response(400, text="Username and password are required")
            kind = body.get("type", "user")
            if kind not in ("admin", "user", "guest"):
                return httpx.Response(400, text="Invalid account type")
            if any(u["username"] == body["username"] for u in self.users.values()):
                return httpx.Response(400, text="Username already taken")
            uid = f"u-new-{next(self._n)}"
            self.users[body["username"].lower()] = {
                "id": uid,
                "username": body["username"],
                "type": kind,
                "password": body["password"],
            }
            perms = body.get("permissions") or {}
            self.can_download[uid] = perms.get("download", True)
            self.active[uid] = bool(body.get("isActive"))
            if perms.get("accessAllLibraries", True) is False:
                self.library.access[uid] = list(body.get("librariesAccessible") or [])
            self.library.progress.setdefault(uid, {})
            return httpx.Response(200, json={"user": self._admin_json(self.by_id(uid))})
        if len(parts) != 3:
            return httpx.Response(404)
        target = next((u for u in self.users.values() if u["id"] == parts[2]), None)
        if target is None:
            return httpx.Response(404)
        if method == "GET":
            return httpx.Response(200, json=self._admin_json(target))
        if method == "PATCH":
            if target["type"] == "root" and caller["type"] != "root":
                return httpx.Response(403)
            for key in ("id", "token", "pash"):
                if key in body:
                    return httpx.Response(400, text=f'Key "{key}" cannot be updated')
            if body.get("password"):
                target["password"] = body["password"]
                self.revoke_all(target["id"])
            if "type" in body and target["type"] != "root":
                if body["type"] not in ("admin", "user", "guest"):
                    return httpx.Response(400, text="Invalid account type")
                target["type"] = body["type"]
            if "isActive" in body:
                self.active[target["id"]] = bool(body["isActive"])
            if isinstance(body.get("permissions"), dict):
                perms = body["permissions"]
                if "download" in perms:
                    self.can_download[target["id"]] = perms["download"]
                if perms.get("accessAllLibraries") is True:
                    self.library.access.pop(target["id"], None)
                elif perms.get("accessAllLibraries") is False:
                    self.library.access[target["id"]] = list(body.get("librariesAccessible") or [])
            return httpx.Response(200, json={"success": True, "user": self._admin_json(target)})
        if method == "DELETE":
            if target["id"] == caller_id:
                return httpx.Response(400)
            if target["type"] == "root":
                return httpx.Response(403)
            del self.users[target["username"].lower()]
            self.revoke_all(target["id"])
            self.library.access.pop(target["id"], None)
            self.library.progress.pop(target["id"], None)
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404)


# --- ABS's live connection ---------------------------------------------------------


class FakeSocket:
    """One live connection, as Socket.IO 4 over a WebSocket looks to Bookend."""

    def __init__(self, live: FakeLive):
        self.live = live
        self.loop = asyncio.get_running_loop()
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent: list[str] = []
        self.user: str | None = None
        self.closed = False
        self.inbox.put_nowait('0{"sid":"fake","upgrades":[],"pingInterval":25000,"pingTimeout":20000}')

    def push(self, message: str | None) -> None:
        """From the test's thread: ABS sends this (None ends the connection)."""
        self.loop.call_soon_threadsafe(self.inbox.put_nowait, message)

    async def recv(self) -> str:
        message = await self.inbox.get()
        if message is None:
            self.closed = True
            raise ConnectionResetError("the connection was closed")
        return message

    async def send(self, message: str) -> None:
        self.sent.append(message)
        if message == "40":
            self.inbox.put_nowait('40{"sid":"fake-socket"}')
        elif message.startswith("42"):
            name, *args = json.loads(message[2:])
            if name == "auth":
                user_id = self.live.abs.access.get(args[0]) if args else None
                if user_id and self.live.abs.active.get(user_id):
                    self.user = user_id
                    self.inbox.put_nowait("42" + json.dumps(["init", {"userId": user_id}]))
                else:
                    self.inbox.put_nowait('42["auth_failed",{"message":"Invalid token"}]')

    async def close(self) -> None:
        self.closed = True


class FakeLive:
    """ABS's live connection: what Bookend's matching listens to."""

    def __init__(self, abs_: FakeAbs):
        self.abs = abs_
        self.connections: list[FakeSocket] = []
        self.urls: list[str] = []
        self.refuse = False

    async def connect(self, url: str) -> FakeSocket:
        self.urls.append(url)
        if self.refuse or self.abs.down:
            raise ConnectionRefusedError("connection refused")
        sock = FakeSocket(self)
        self.connections.append(sock)
        return sock

    def open(self) -> list[FakeSocket]:
        return [c for c in self.connections if c.user and not c.closed]

    def send(self, name: str, data) -> int:
        """ABS sends an event to every signed-in connection."""
        socks = self.open()
        for sock in socks:
            sock.push("42" + json.dumps([name, data]))
        return len(socks)

    def drop(self) -> None:
        for sock in self.open():
            sock.push(None)
