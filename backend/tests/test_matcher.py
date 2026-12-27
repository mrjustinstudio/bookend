"""Matching in the background: Audiobookshelf's live connection (over a
real WebSocket here), new books from its events, the one-time look through
the library, catching up after a drop, and the switches."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from websockets.asyncio.server import serve

from bookend.services import abs_socket, matcher, matching

from .conftest import ROOT, client_for
from .fake_library import ARMADA, AUDIO, PHM, SOLO, WEIR, _book


def test_where_the_live_connection_is():
    assert abs_socket.socket_url("http://abs.test") == "ws://abs.test/socket.io/?EIO=4&transport=websocket"
    assert (
        abs_socket.socket_url("https://books.example/audiobookshelf/")
        == "wss://books.example/audiobookshelf/socket.io/?EIO=4&transport=websocket"
    )


# --- the protocol, over a real WebSocket ---------------------------------------------


async def _abs_like(ws, seen: list, *, key: str = "good-key") -> None:
    """Socket.IO 4 as ABS speaks it, for one connection."""
    await ws.send(
        '0{"sid":"abc","upgrades":[],"pingInterval":25000,"pingTimeout":20000,"maxPayload":1000000}'
    )
    seen.append(await ws.recv())  # 40
    await ws.send('40{"sid":"def"}')
    auth = await ws.recv()
    seen.append(auth)
    if json.loads(auth[2:])[1] != key:
        await ws.send('42["auth_failed",{"message":"Invalid token"}]')
        await ws.wait_closed()
        return
    await ws.send('42["init",{"userId":"u-root"}]')
    await ws.send("2")
    seen.append(await ws.recv())  # 3
    await ws.send('42["item_updated",{"id":"item-old"}]')
    await ws.send('42["item_added",{"id":"item-x","mediaType":"book"}]')
    await ws.send('421["items_added",[{"id":"a"},{"id":"b"}]]')
    await ws.wait_closed()


def _listen_to(handler, key: str) -> tuple[list, list, int]:
    seen: list = []
    events: list = []
    ready: list = []

    async def run() -> None:
        async with serve(lambda ws: handler(ws, seen), "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            stop = asyncio.Event()

            def on_event(name, data):
                events.append((name, data))
                if len(events) == 3:
                    stop.set()

            await abs_socket.listen(
                abs_socket.connect,
                f"ws://127.0.0.1:{port}/socket.io/?EIO=4&transport=websocket",
                key,
                on_ready=lambda: ready.append(True),
                on_event=on_event,
                stop=stop,
            )

    asyncio.run(asyncio.wait_for(run(), 15))
    return seen, events, len(ready)


def test_signing_in_and_hearing_about_new_books():
    seen, events, ready = _listen_to(_abs_like, "good-key")
    assert seen == ["40", '42["auth", "good-key"]', "3"]
    assert ready == 1
    assert events == [
        ("item_updated", {"id": "item-old"}),
        ("item_added", {"id": "item-x", "mediaType": "book"}),
        ("items_added", [{"id": "a"}, {"id": "b"}]),
    ]


def test_a_key_abs_turns_down():
    with pytest.raises(abs_socket.SignInRefused):
        _listen_to(_abs_like, "bad-key")


# --- the queue, with the fake Audiobookshelf -----------------------------------------


def wait_for(check, seconds: float = 10.0):
    end = time.monotonic() + seconds
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > end:
            raise AssertionError("timed out")
        time.sleep(0.02)


@pytest.fixture
def running(app, abs_server):
    """Bookend running (so matching runs), signed in as root."""
    abs_server.library.add_book_without_chapters(asin=None)
    with client_for(app) as c:
        assert c.post("/api/auth/login", json=ROOT).status_code == 200
        yield c


def state(c) -> dict:
    return c.get("/api/admin/matching").json()


def connect_key(c, abs_server) -> None:
    r = c.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")})
    assert r.status_code == 200, r.text


def test_without_the_admin_key_it_waits(running, abs_server):
    page = wait_for(lambda: (p := state(running))["status"]["connection"]["state"] == "off" and p)
    assert "Settings, under Connections" in page["status"]["connection"]["detail"]
    assert abs_server.live.connections == []
    assert running.post("/api/admin/matching/run").status_code == 409


def test_the_first_time_it_looks_through_the_library(running, abs_server):
    connect_key(running, abs_server)
    wait_for(lambda: state(running)["status"]["connection"]["state"] == "listening")
    assert abs_server.live.urls == ["ws://abs.test/socket.io/?EIO=4&transport=websocket"]
    # The book Audible knows is matched and given chapters; Project Hail
    # Mary and Armada (no ASIN, no good match on Audible) wait for a look.
    page = wait_for(
        lambda: (p := state(running))["counts"]["chapters"] == 1 and p["counts"]["look"] == 2 and p
    )
    assert page["counts"]["matched"] == 1
    assert {b["item_id"] for b in page["look"]} == {PHM, ARMADA}
    assert all(c["by"] is None for c in page["history"])  # automatic
    wait_for(lambda: matching_setting(matching.BACKFILL) == "done")

    # A new book from ABS's folder watcher is matched straight away.
    new = _book("item-new", AUDIO, "The Lone File", (WEIR, "Andy Weir"), tracks=1, duration=3600.0)
    new["media"]["chapters"] = []
    new["addedAt"] = 1_766_000_000_000
    abs_server.library.items["item-new"] = new
    assert abs_server.live.send("item_added", new) == 1
    page = wait_for(lambda: (p := state(running))["counts"]["chapters"] == 2 and p)
    assert {c["item_id"] for c in page["history"]} == {SOLO, "item-new"}
    assert matching_setting(matching.LAST_ADDED) == "1766000000000"
    # Books that need nothing, and other events, are left alone.
    searches = len(abs_server.library.book_searches)
    finished = {**abs_server.library.items[PHM]}
    finished["media"] = {
        **finished["media"],
        "metadata": {**finished["media"]["metadata"], "asin": "B000PHM001"},
    }
    abs_server.live.send("items_added", [finished])
    abs_server.live.send("item_updated", new)
    time.sleep(0.2)
    assert len(abs_server.library.book_searches) == searches


def test_after_a_drop_it_catches_up(running, abs_server, monkeypatch):
    monkeypatch.setattr(matcher, "RECONNECT", (0.05,))
    connect_key(running, abs_server)
    wait_for(lambda: matching_setting(matching.BACKFILL) == "done")
    done = state(running)["counts"]["chapters"]
    abs_server.live.refuse = True
    abs_server.live.drop()
    wait_for(lambda: state(running)["status"]["connection"]["state"] == "problem")
    assert "Trying again" in state(running)["status"]["connection"]["detail"]
    # Added while the connection was down: no event reaches Bookend.
    abs_server.library.add_book_without_chapters(asin=None, item_id="item-missed", added_at=1_767_000_000_000)
    abs_server.live.refuse = False
    page = wait_for(lambda: (p := state(running))["counts"]["chapters"] == done + 1 and p)
    assert page["status"]["connection"]["state"] == "listening"
    assert any(c["item_id"] == "item-missed" for c in page["history"])


def test_switched_off_it_doesnt_listen(running, abs_server):
    connect_key(running, abs_server)
    wait_for(lambda: state(running)["status"]["connection"]["state"] == "listening")
    running.put("/api/admin/matching/settings", json={"auto": False, "chapters": False})
    page = wait_for(lambda: (p := state(running))["status"]["connection"]["state"] == "off" and p)
    assert "off" in page["status"]["connection"]["detail"]
    wait_for(lambda: abs_server.live.open() == [])
    running.put("/api/admin/matching/settings", json={"chapters": True})
    wait_for(lambda: state(running)["status"]["connection"]["state"] == "listening")


def test_match_everything_now(running, abs_server):
    connect_key(running, abs_server)
    wait_for(lambda: matching_setting(matching.BACKFILL) == "done")
    assert state(running)["counts"]["look"] == 2
    searches = len(abs_server.library.book_searches)
    r = running.post("/api/admin/matching/run")
    assert r.status_code == 200 and r.json()["queued"] == 2  # the two waiting for a look
    wait_for(lambda: len(abs_server.library.book_searches) > searches)
    wait_for(lambda: state(running)["status"]["run"]["current"] is None)


def test_audible_trouble_makes_the_queue_wait(running, abs_server):
    abs_server.library.book_search_fails = True
    connect_key(running, abs_server)
    page = wait_for(lambda: (p := state(running))["status"]["audible"] and p)
    assert page["status"]["audible"]["until"] > time.time() + 200
    assert page["status"]["waiting"] >= 1
    # Try again stops the wait.
    abs_server.library.book_search_fails = False
    running.post("/api/admin/matching/retry")
    wait_for(lambda: state(running)["counts"]["chapters"] == 1)


def test_a_key_that_cant_change_books(running, abs_server):
    abs_server.users["boss"] = {
        "id": "u-boss",
        "username": "boss",
        "type": "admin",
        "password": "boss password",
    }
    abs_server.can_download["u-boss"] = True
    abs_server.active["u-boss"] = True
    abs_server.library.progress["u-boss"] = {}
    connect_key(running, abs_server)
    wait_for(lambda: state(running)["status"]["connection"]["state"] == "listening")
    r = running.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-boss")})
    assert r.status_code == 200
    page = wait_for(lambda: (p := state(running))["status"]["connection"]["state"] == "problem" and p)
    assert "Can Update" in page["status"]["connection"]["detail"]


def matching_setting(key: str) -> str:
    from bookend.db import SessionLocal

    with SessionLocal() as db:
        return matching.setting(db, key)
