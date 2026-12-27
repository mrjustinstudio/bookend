"""Fix this book: the cover search, found pictures passed through Bookend,
and admins setting a cover or correcting details in Audiobookshelf."""

import json

import httpx
import pytest

from bookend.services import covers

from .fake_library import PHM, RAMA

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def picture_site(app, content=PNG):
    asked = []

    def handle(request):
        asked.append(str(request.url))
        return httpx.Response(200, content=content, headers={"content-type": "image/png"})

    app.state.picture_transport = httpx.MockTransport(handle)
    return asked


def test_cover_search_finds_pictures_shown_through_bookend(app, root, kid, abs_server):
    asked = picture_site(app)
    r = root.get(f"/api/items/{PHM}/covers").json()
    assert r["title"] == "Project Hail Mary" and r["author"] == "Andy Weir"
    assert [x["from"] for x in r["results"]] == ["covers.openlibrary.org", "m.media-amazon.com"]
    assert abs_server.library.cover_searches[-1] == {
        "title": "Project Hail Mary",
        "author": "Andy Weir",
        "provider": "best",
    }
    first = r["results"][0]
    assert first["picture"] == f"/api/covers/found/{first['token']}"
    shown = kid.get(first["picture"])  # anyone signed in may look
    assert shown.status_code == 200 and shown.content == PNG and shown.headers["content-type"] == "image/png"
    assert asked == ["https://covers.openlibrary.org/b/id/1-L.jpg"]
    # Another title and source.
    root.get(f"/api/items/{PHM}/covers", params={"title": "Artemis", "author": "", "provider": "openlibrary"})
    assert abs_server.library.cover_searches[-1]["provider"] == "openlibrary"
    assert abs_server.library.cover_searches[-1]["title"] == "Artemis"
    assert root.get(f"/api/items/{PHM}/covers", params={"provider": "evil"}).status_code == 422
    # Only tokens a search gave out.
    assert root.get(f"/api/covers/found/{'0' * 32}").status_code == 404
    assert root.get("/api/covers/found/not-a-token").status_code in (404, 422)
    assert kid.get(f"/api/items/{RAMA}/covers").status_code == 403  # a book the kid can't see


def test_a_found_picture_must_be_a_picture(app, root):
    picture_site(app, content=b"<html>not a picture</html>")
    token = root.get(f"/api/items/{PHM}/covers").json()["results"][0]["token"]
    r = root.get(f"/api/covers/found/{token}")
    assert r.status_code == 415


def test_found_pictures_only_come_from_public_websites():
    for url in ("http://127.0.0.1:9/x.jpg", "http://192.168.1.10/x.jpg", "file:///etc/passwd", "ftp://a/b"):
        with pytest.raises(covers.PictureError) as e:
            covers.fetch(url)
        assert e.value.status == 400
    assert covers.picture_kind(PNG) == "image/png"
    assert covers.picture_kind(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert covers.picture_kind(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert covers.picture_kind(b"%PDF-1.7") is None


def test_admins_set_a_found_or_linked_cover(root, kid, abs_server):
    token = root.get(f"/api/items/{PHM}/covers").json()["results"][1]["token"]
    assert kid.post(f"/api/items/{PHM}/cover", json={"found": token}).status_code == 403
    assert root.post(f"/api/items/{PHM}/cover", json={"found": token}).json() == {"ok": True}
    assert abs_server.library.cover_sets[-1] == {
        "item": PHM,
        "url": "https://m.media-amazon.com/images/I/2.jpg",
    }
    root.post(f"/api/items/{PHM}/cover", json={"link": "https://example.com/cover.jpg"})
    assert abs_server.library.cover_sets[-1]["url"] == "https://example.com/cover.jpg"
    assert root.post(f"/api/items/{PHM}/cover", json={}).status_code == 422
    assert (
        root.post(f"/api/items/{PHM}/cover", json={"found": token, "link": "https://a/b"}).status_code == 422
    )
    assert root.post(f"/api/items/{PHM}/cover", json={"link": "javascript:alert(1)"}).status_code == 422
    assert root.post(f"/api/items/{PHM}/cover", json={"found": "f" * 32}).status_code == 404


def test_admins_upload_a_cover(root, kid, abs_server):
    headers = {"content-type": "image/png"}
    assert kid.post(f"/api/items/{PHM}/cover/upload", content=PNG, headers=headers).status_code == 403
    r = root.post(f"/api/items/{PHM}/cover/upload", content=PNG, headers=headers)
    assert r.status_code == 200, r.text
    sent = abs_server.library.cover_sets[-1]["file"]
    assert b'name="cover"; filename="cover.png"' in sent and PNG in sent
    assert (
        root.post(f"/api/items/{PHM}/cover/upload", content=b"%PDF-1.7", headers=headers).status_code == 415
    )
    big = PNG + b"\x00" * covers.MAX_PICTURE
    assert root.post(f"/api/items/{PHM}/cover/upload", content=big, headers=headers).status_code == 413


def test_admins_correct_details(root, kid, abs_server):
    details = {
        "title": "Project Hail Mary",
        "subtitle": "",
        "authors": ["Andy Weir"],
        "narrators": ["Ray Porter"],
        "series": [{"name": "Standalone", "sequence": "1"}],
        "published_year": "2021",
        "isbn": "9780593135204",
        "genres": ["Science Fiction"],
        "tags": ["space"],
    }
    assert kid.patch(f"/api/items/{PHM}/details", json=details).status_code == 403
    assert root.patch(f"/api/items/{PHM}/details", json=details).json() == {"ok": True}
    body = abs_server.library.media_updates[-1]["body"]
    assert body["metadata"]["authors"] == [{"name": "Andy Weir"}]
    assert body["metadata"]["series"] == [{"name": "Standalone", "sequence": "1"}]
    assert body["metadata"]["subtitle"] is None and body["metadata"]["publishedYear"] == "2021"
    assert body["tags"] == ["space"] and "description" not in body["metadata"]
    book = root.get(f"/api/items/{PHM}").json()
    assert book["series_list"][0]["name"] == "Standalone" and book["tags"] == ["space"]
    assert root.patch(f"/api/items/{PHM}/details", json={}).status_code == 422
    assert root.patch(f"/api/items/{PHM}/details", json={"published_year": "21st"}).status_code == 422
    assert json.loads(json.dumps(body))  # plain JSON
