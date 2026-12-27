from bookend.services.reading import readable

from .conftest import KID, sign_in
from .fake_library import EBOOK_BYTES, PHM, RAMA, RAMA2

CFI = "epubcfi(/6/14!/4/2/10/2[c3p2]/1:0)"


def test_the_ebook_file_comes_through_bookend(root):
    r = root.get(f"/api/items/{RAMA}/ebook")
    assert r.status_code == 200
    assert r.content == EBOOK_BYTES
    assert r.headers["content-type"] == "application/epub+zip"
    assert r.headers["accept-ranges"] == "bytes"
    # Never shown as a page of Bookend's own.
    assert r.headers["content-disposition"] == "attachment"
    assert r.headers["content-security-policy"].startswith("sandbox")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_pdfs_come_in_pieces(root):
    r = root.get(f"/api/items/{RAMA2}/ebook", headers={"Range": "bytes=10-19"})
    assert r.status_code == 206
    assert r.content == EBOOK_BYTES[10:20]
    assert r.headers["content-range"] == f"bytes 10-19/{len(EBOOK_BYTES)}"
    assert r.headers["content-type"] == "application/pdf"


def test_no_ebook_and_no_access(app, root, client):
    assert root.get(f"/api/items/{PHM}/ebook").status_code == 404
    assert root.get("/api/items/nope/ebook").status_code == 404
    assert client.get(f"/api/items/{RAMA}/ebook").status_code == 401
    kid = sign_in(app, KID)  # sees only the audiobooks
    r = kid.get(f"/api/items/{RAMA}/ebook")
    assert r.status_code == 403
    assert r.json()["detail"] == "Audiobookshelf doesn't let you see that."


def test_reading_place_starts_empty(root):
    r = root.get(f"/api/items/{RAMA2}/reading").json()
    assert r == {"location": None, "fraction": 0.0, "finished": False, "last_update": None}


def test_reading_place_is_saved_with_audiobookshelf(app, root):
    r = root.put(f"/api/items/{RAMA}/reading", json={"location": CFI, "fraction": 0.123456})
    assert r.json() == {"saved": True}
    # Any other device of the same person picks it up.
    phone = sign_in(app, {"username": "Robin", "password": "root password 1"}, ip="192.168.1.60")
    place = phone.get(f"/api/items/{RAMA}/reading").json()
    assert place["location"] == CFI and place["fraction"] == 0.1235
    assert place["last_update"] > 0
    book = phone.get(f"/api/items/{RAMA}").json()
    assert book["progress"]["ebook_location"] == CFI


def test_reading_place_is_each_persons_own(app, root):
    root.put(f"/api/items/{PHM}/reading", json={"location": "12", "fraction": 0.5})
    kid = sign_in(app, KID)
    assert kid.get(f"/api/items/{PHM}/reading").json()["location"] is None


def test_reading_place_is_checked(root, client):
    bad = [
        {"location": "", "fraction": 0.1},
        {"location": "x" * 4001, "fraction": 0.1},
        {"location": CFI, "fraction": 1.5},
        {"location": CFI},
    ]
    for body in bad:
        assert root.put(f"/api/items/{RAMA}/reading", json=body).status_code == 422, body
    assert client.put(f"/api/items/{RAMA}/reading", json={"location": CFI, "fraction": 0}).status_code == 401
    assert root.get("/api/items/bad id/reading").status_code in (404, 422)


def test_formats_the_reader_opens():
    for fmt in ("epub", "EPUB", "pdf", "mobi", "azw3", "fb2", "cbz"):
        assert readable(fmt), fmt
    for fmt in ("cbr", "", None, "docx"):
        assert not readable(fmt), fmt
