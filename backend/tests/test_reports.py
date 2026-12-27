"""Report a problem with a book; admins see the open reports and close them."""

from .fake_library import ARMADA, PHM, RAMA


def test_anyone_reports_a_problem_and_sees_where_it_stands(root, kid):
    r = kid.post(
        f"/api/items/{PHM}/reports", json={"kind": "wrong_cover", "note": "It's another book's cover."}
    )
    assert r.status_code == 200, r.text
    made = r.json()
    assert made["title"] == "Project Hail Mary" and made["status"] == "open"
    assert made["kind_label"] == "Wrong cover"
    # The same kind again while open adds to it.
    again = kid.post(f"/api/items/{PHM}/reports", json={"kind": "wrong_cover", "note": "Still wrong."}).json()
    assert again["id"] == made["id"] and again["note"] == "It's another book's cover.\nStill wrong."
    kid.post(f"/api/items/{PHM}/reports", json={"kind": "wrong_details"})
    mine = kid.get(f"/api/items/{PHM}/reports").json()
    assert [m["kind"] for m in mine] == ["wrong_details", "wrong_cover"]
    assert root.get(f"/api/items/{PHM}/reports").json() == []  # only your own

    listed = root.get("/api/admin/reports").json()
    assert listed["open"] == 2 and {i["who"] for i in listed["items"]} == {"kid"}
    assert root.get("/api/admin/reports/count").json() == {"open": 2}

    fixed = root.patch(f"/api/admin/reports/{made['id']}", json={"status": "fixed"}).json()
    assert fixed["status"] == "fixed"
    assert {m["kind"]: m["status"] for m in kid.get(f"/api/items/{PHM}/reports").json()} == {
        "wrong_cover": "fixed",
        "wrong_details": "open",
    }
    assert root.get("/api/admin/reports").json()["open"] == 1
    assert len(root.get("/api/admin/reports", params={"show": "all"}).json()["items"]) == 2
    # Reporting again after a fix makes a new report.
    new = kid.post(f"/api/items/{PHM}/reports", json={"kind": "wrong_cover"}).json()
    assert new["id"] != made["id"]


def test_only_books_you_can_see_and_only_known_kinds(kid):
    assert kid.post(f"/api/items/{RAMA}/reports", json={"kind": "other"}).status_code == 403
    assert kid.post(f"/api/items/{ARMADA}/reports", json={"kind": "weird"}).status_code == 422
    assert (
        kid.post(f"/api/items/{ARMADA}/reports", json={"kind": "other", "note": "x" * 1001}).status_code
        == 422
    )


def test_reports_list_is_for_admins(kid, root):
    assert kid.get("/api/admin/reports").status_code == 403
    assert kid.get("/api/admin/reports/count").status_code == 403
    assert kid.patch("/api/admin/reports/1", json={"status": "done"}).status_code == 403
    assert root.patch("/api/admin/reports/999", json={"status": "done"}).status_code == 404


def test_signed_out_gets_401_and_unknown_api_paths_404(client):
    for method, path in [
        ("get", "/api/admin/reports"),
        ("get", "/api/admin/reports/count"),
        ("get", "/api/admin/collection-rules"),
        ("get", "/api/collections"),
        ("post", "/api/items/li_1/cover"),
        ("get", "/api/all"),
    ]:
        assert getattr(client, method)(path).status_code == 401, path
    assert client.get("/api/no-such-thing").status_code == 404
