import logging

from bookend.db import SessionLocal
from bookend.models import Connection
from bookend.services import connections


def test_nothing_is_connected_at_first(root):
    r = root.get("/api/admin/connections").json()
    assert r["abs_admin"]["saved"] is False and r["abs_admin"]["ok"] is False
    assert r["abs_admin"]["detail"] == "Not added yet."
    assert r["kavita"]["name"] == "Kavita key"
    assert r["kavita"]["url"] == "http://127.0.0.1:5000"


def test_only_admins(kid, client):
    assert kid.get("/api/admin/connections").status_code == 403
    assert kid.put("/api/admin/connections/abs_admin", json={"key": "x" * 20}).status_code == 403
    assert client.get("/api/admin/connections").status_code == 401


def test_an_admin_key_is_checked_then_kept(root, abs_server, caplog):
    key = abs_server.api_key("u-root")
    with caplog.at_level(logging.INFO):
        r = root.put("/api/admin/connections/abs_admin", json={"key": f"  {key}\n"})
    assert r.status_code == 200
    saved = r.json()["abs_admin"]
    assert saved["saved"] and saved["ok"]
    assert saved["detail"] == "Works. It acts as Robin (root)."
    assert saved["saved_by"] == "Robin"
    # The key itself never comes back, and isn't logged.
    assert key not in r.text
    assert key not in root.get("/api/admin/connections").text
    assert key not in caplog.text
    with SessionLocal() as db:
        assert connections.key_for(db, "abs_admin") == key


def test_keys_that_cant_do_the_job_are_turned_down(root, abs_server):
    r = root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-kid")})
    assert r.status_code == 422
    assert r.json()["detail"] == "This key belongs to kid, who isn't an Audiobookshelf admin."
    r = root.put("/api/admin/connections/abs_admin", json={"key": "not-a-real-key-at-all"})
    assert r.json()["detail"] == "Audiobookshelf turned this key down. Check it was copied whole."
    abs_server.down = True
    r = root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")})
    assert r.status_code == 422
    assert "Can't reach Audiobookshelf" in r.json()["detail"]
    assert root.get("/api/admin/connections").json()["abs_admin"]["saved"] is False
    assert root.put("/api/admin/connections/abs_admin", json={"key": "short"}).status_code == 422
    assert root.put("/api/admin/connections/plex", json={"key": "x" * 20}).status_code == 422


def test_check_again_notices_a_key_that_stopped_working(root, abs_server):
    key = abs_server.api_key("u-root")
    root.put("/api/admin/connections/abs_admin", json={"key": key})
    abs_server.access.pop(key)  # removed on ABS's API Keys page
    r = root.post("/api/admin/connections/abs_admin/check").json()["abs_admin"]
    assert r["saved"] and not r["ok"]
    assert r["detail"] == "Audiobookshelf turned this key down. Check it was copied whole."
    assert root.post("/api/admin/connections/kavita/check").status_code == 404


def test_remove_a_key(root, abs_server):
    root.put("/api/admin/connections/abs_admin", json={"key": abs_server.api_key("u-root")})
    r = root.delete("/api/admin/connections/abs_admin").json()
    assert r["abs_admin"]["saved"] is False
    with SessionLocal() as db:
        assert db.query(Connection).count() == 0
        try:
            connections.key_for(db, "abs_admin")
        except connections.NotConnected as e:
            assert "Settings, under Connections" in str(e)
        else:
            raise AssertionError("expected NotConnected")
