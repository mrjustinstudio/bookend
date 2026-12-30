from bookend.db import SessionLocal
from bookend.models import Connection, Setting


def _connect(kind: str, ok: bool = True) -> None:
    with SessionLocal() as db:
        db.merge(Connection(kind=kind, key="made-up-key", ok=ok, detail="Works." if ok else "Turned down."))
        db.commit()


def _states(r) -> dict:
    return {s["id"]: s["state"] for s in r.json()["steps"]}


def test_a_new_bookend_has_every_step_to_do(root):
    r = root.get("/api/admin/setup")
    assert r.status_code == 200
    body = r.json()
    assert [s["id"] for s in body["steps"]] == [
        "abs_admin",
        "kavita",
        "bindarr",
        "navidrome",
        "mail",
        "google_books",
    ]
    assert set(_states(r).values()) == {"todo"}
    assert body["left"] == 6
    assert body["fresh"] is True
    assert body["hidden"] is False and body["seen"] is False
    # Only the Audiobookshelf key is needed; the rest can be skipped.
    assert [s["id"] for s in body["steps"] if not s["optional"]] == ["abs_admin"]


def test_steps_follow_the_connections(root):
    _connect("abs_admin")
    _connect("kavita", ok=False)
    with SessionLocal() as db:
        db.merge(Setting(key="mail_smtp_host", value="smtp.example.test"))
        db.merge(Setting(key="mail_smtp_from", value="books@example.test"))
        db.commit()
    r = root.get("/api/admin/setup")
    states = _states(r)
    assert states["abs_admin"] == "done"
    assert states["mail"] == "done"
    # Saved but not working still needs fixing.
    assert states["kavita"] == "broken"
    assert r.json()["left"] == 4
    assert r.json()["fresh"] is False


def test_skipping_a_step_takes_it_off_the_count(root):
    r = root.post("/api/admin/setup/skip", json={"step": "bindarr"})
    assert r.status_code == 200
    assert _states(r)["bindarr"] == "skipped"
    assert r.json()["left"] == 5
    # Skipped is kept, and can be undone.
    assert _states(root.get("/api/admin/setup"))["bindarr"] == "skipped"
    r = root.post("/api/admin/setup/skip", json={"step": "bindarr", "skipped": False})
    assert _states(r)["bindarr"] == "todo"
    assert r.json()["left"] == 6


def test_a_skipped_step_that_gets_connected_is_done(root):
    root.post("/api/admin/setup/skip", json={"step": "kavita"})
    _connect("kavita")
    assert _states(root.get("/api/admin/setup"))["kavita"] == "done"


def test_no_such_step(root):
    assert root.post("/api/admin/setup/skip", json={"step": "nope"}).status_code == 404


def test_the_audiobookshelf_key_cant_be_skipped(root):
    r = root.post("/api/admin/setup/skip", json={"step": "abs_admin"})
    assert r.status_code == 400
    assert _states(root.get("/api/admin/setup"))["abs_admin"] == "todo"


def test_hiding_the_strip_and_opening_the_list_are_kept(root):
    assert root.post("/api/admin/setup/hidden", json={"on": True}).json()["hidden"] is True
    assert root.post("/api/admin/setup/seen").json()["seen"] is True
    body = root.get("/api/admin/setup").json()
    assert body["hidden"] is True and body["seen"] is True
    assert root.post("/api/admin/setup/hidden", json={"on": False}).json()["hidden"] is False


def test_a_broken_skipped_list_reads_as_nothing_skipped(root):
    with SessionLocal() as db:
        db.merge(Setting(key="setup.skipped", value="{not json"))
        db.commit()
    assert root.get("/api/admin/setup").json()["left"] == 6


def test_only_admins(kid, client):
    assert kid.get("/api/admin/setup").status_code == 403
    assert kid.post("/api/admin/setup/skip", json={"step": "kavita"}).status_code == 403
    assert kid.post("/api/admin/setup/hidden", json={"on": True}).status_code == 403
    assert kid.post("/api/admin/setup/seen").status_code == 403
    assert client.get("/api/admin/setup").status_code == 401
