"""Choose my cover: pictures people put up (checked, upright, cleaned and
shrunk), the shared gallery, each person's own choice shown everywhere,
collection artwork, and taking pictures down."""

import io

import pytest
from PIL import Image

from bookend.services import covers, pictures

from .fake_kavita import SAGA
from .fake_library import ARMADA, PHM, RAMA
from .test_collections import phm_ebook
from .test_comics import connect
from .test_covers import picture_site


@pytest.fixture(autouse=True)
def no_pictures_yet():
    for old in pictures.folder().glob("*"):
        old.unlink()


def jpeg(width=300, height=200, color=(200, 30, 30), **extra) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, "JPEG", **extra)
    return buf.getvalue()


def with_exif() -> bytes:
    """A photo taken sideways (orientation 6) that says where it was taken."""
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: turn right
    exif[0x010F] = "PhoneMaker"
    exif[0x8825] = {1: "N", 2: (37.0, 46.0, 30.0)}  # GPS
    return jpeg(400, 100, exif=exif)


def upload(client, target, content, **params):
    return client.post("/api/pictures", params={"target": target, **params}, content=content)


def cover_of(client, item_id):
    return client.get(f"/api/items/{item_id}").json()["cover"]


def test_pictures_are_cleaned_turned_upright_and_shrunk(monkeypatch):
    data, w, h = pictures.prepare(with_exif())
    with Image.open(io.BytesIO(data)) as img:
        assert img.format == "WEBP" and (w, h) == (100, 400) == img.size  # turned upright
        assert not img.getexif() and "exif" not in img.info  # nothing about the camera or place
    data, w, h = pictures.prepare(jpeg(4000, 3000))
    assert (w, h) == (2000, 1500)
    with pytest.raises(covers.PictureError) as e:
        pictures.prepare(b"GIF89a not really")
    assert e.value.status == 415
    with pytest.raises(covers.PictureError):
        pictures.prepare(b"just words")
    with pytest.raises(covers.PictureError) as e:
        pictures.prepare(jpeg(20, 20))
    assert e.value.status == 422
    monkeypatch.setattr(pictures, "MAX_PIXELS", 1000)
    with pytest.raises(covers.PictureError) as e:
        pictures.prepare(jpeg(100, 100))
    assert e.value.status == 413


def test_my_cover_shows_only_for_me_everywhere(root, kid, abs_server):
    phm_ebook(abs_server)
    usual = cover_of(kid, PHM)
    r = upload(kid, f"abs:{PHM}", with_exif())
    assert r.status_code == 200, r.text
    mine = r.json()["picture"]
    assert r.json()["chosen"] is True and mine.startswith("/api/pictures/")
    # The kid sees it on the book page, in the library and in All, on every copy...
    assert cover_of(kid, PHM) == mine
    listed = kid.get("/api/libraries/lib-audio/items").json()["items"]
    assert next(b for b in listed if b["id"] == PHM)["cover"] == mine
    every = kid.get("/api/all?limit=200").json()["items"]
    assert next(b for b in every if b["title"] == "Project Hail Mary")["cover"] == mine
    # ...and the ebook copy (the root can see it) is chosen too, for the kid only.
    assert cover_of(root, PHM) == usual
    shown = kid.get(mine)
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/webp"
    assert "immutable" in shown.headers["cache-control"]
    small = kid.get(mine, params={"width": 50})
    with Image.open(io.BytesIO(small.content)) as img:
        assert max(img.size) == 50
    # Back to the usual cover.
    assert kid.put("/api/pictures/choice", json={"target": f"abs:{PHM}", "picture_id": None}).json() == {
        "ok": True
    }
    assert cover_of(kid, PHM) == usual


def test_the_gallery_is_shared_and_hides_whose(root, kid, abs_server):
    pid = upload(kid, f"abs:{PHM}", jpeg(), choose="false").json()["id"]
    assert kid.get(f"/api/items/{PHM}").json()["cover"] != pictures.address(pid)  # not chosen
    again = upload(kid, f"abs:{PHM}", jpeg(), choose="false").json()["id"]
    assert again == pid  # the same picture twice is one picture
    seen = root.get("/api/pictures", params={"target": f"abs:{PHM}"}).json()
    assert seen["chosen"] is None and seen["everyone"] is None
    assert seen["pictures"] == [
        {
            "id": pid,
            "picture": f"/api/pictures/{pid}",
            "width": 300,
            "height": 200,
            "yours": False,
            "can_remove": True,
        }
    ]
    assert "account" not in str(seen) and "kid" not in str(seen)
    # Someone else chooses it from the gallery.
    assert (
        root.put("/api/pictures/choice", json={"target": f"abs:{PHM}", "picture_id": pid}).status_code == 200
    )
    assert cover_of(root, PHM) == pictures.address(pid)
    assert root.get("/api/pictures", params={"target": f"abs:{PHM}"}).json()["chosen"] == pid
    mine = kid.get("/api/pictures", params={"target": f"abs:{PHM}"}).json()["pictures"][0]
    assert mine["yours"] is True and mine["can_remove"] is True
    # Only books the person can see.
    assert kid.get("/api/pictures", params={"target": f"abs:{RAMA}"}).status_code == 404
    assert upload(kid, f"abs:{RAMA}", jpeg()).status_code == 404
    assert kid.get("/api/pictures", params={"target": "evil:1"}).status_code == 422
    assert (
        kid.put("/api/pictures/choice", json={"target": f"abs:{ARMADA}", "picture_id": "0" * 32}).status_code
        == 404
    )
    assert upload(kid, f"abs:{PHM}", b"not a picture").status_code == 415


def test_taking_pictures_down(app, root, kid, abs_server):
    usual = cover_of(root, PHM)
    pid = upload(kid, f"abs:{PHM}", jpeg()).json()["id"]
    root.put("/api/pictures/choice", json={"target": f"abs:{PHM}", "picture_id": pid})
    other = upload(root, f"abs:{PHM}", jpeg(color=(0, 0, 200)), choose="false").json()["id"]
    assert cover_of(root, PHM) == cover_of(kid, PHM) == pictures.address(pid)
    assert kid.delete(f"/api/pictures/{other}").status_code == 403  # not the kid's
    assert kid.delete(f"/api/pictures/{pid}").json() == {"ok": True}  # the kid's own
    assert kid.get(f"/api/pictures/{pid}").status_code == 404
    # Everyone who chose it is back to the usual cover.
    assert cover_of(root, PHM) == usual
    assert not cover_of(kid, PHM).startswith("/api/pictures/")
    assert len(list(pictures.folder().glob("*.webp"))) == 1
    assert root.delete(f"/api/pictures/{other}").json() == {"ok": True}  # an admin can take any down
    assert list(pictures.folder().glob("*.webp")) == []
    assert root.delete(f"/api/pictures/{other}").status_code == 404


def test_a_found_cover_as_my_own(app, root, abs_server):
    picture_site(app, content=jpeg(500, 500))
    found = root.get(f"/api/items/{PHM}/covers").json()["results"][0]["token"]
    r = root.post("/api/pictures/found", params={"target": f"abs:{PHM}"}, json={"found": found})
    assert r.status_code == 200, r.text
    assert cover_of(root, PHM) == r.json()["picture"]
    gone = root.post("/api/pictures/found", params={"target": f"abs:{PHM}"}, json={"found": "0" * 32})
    assert gone.status_code == 404


def test_collection_artwork(root, kid, abs_server):
    cid = root.post("/api/collections/shared", json={"name": "Space", "items": [PHM]}).json()["id"]
    target = f"shared:{cid}"
    pid = upload(root, target, jpeg(), choose="false").json()["id"]
    # An admin chooses it for everyone; the kid can't.
    assert (
        kid.put(
            "/api/pictures/choice", json={"target": target, "picture_id": pid, "everyone": True}
        ).status_code
        == 403
    )
    assert (
        root.put(
            "/api/pictures/choice", json={"target": target, "picture_id": pid, "everyone": True}
        ).status_code
        == 200
    )
    shared = kid.get("/api/collections").json()["shared"]
    assert next(c for c in shared if c["id"] == cid)["picture"] == pictures.address(pid)
    assert kid.get(f"/api/collections/shared/{cid}").json()["picture"] == pictures.address(pid)
    # The kid's own picture wins, for the kid.
    own = upload(kid, target, jpeg(color=(9, 9, 9))).json()["id"]
    assert kid.get(f"/api/collections/shared/{cid}").json()["picture"] == pictures.address(own)
    assert root.get(f"/api/collections/shared/{cid}").json()["picture"] == pictures.address(pid)
    gallery = root.get("/api/pictures", params={"target": target}).json()
    assert gallery["everyone"] == pid and gallery["can_choose_for_everyone"] is True
    # A personal collection: only its owner.
    mine = kid.post("/api/collections/mine", json={"name": "Faves"}).json()["id"]
    assert upload(root, f"mine:{mine}", jpeg()).status_code == 404
    pic = upload(kid, f"mine:{mine}", jpeg()).json()["id"]
    assert kid.get(f"/api/collections/mine/{mine}").json()["picture"] == pictures.address(pic)
    assert (
        kid.put(
            "/api/pictures/choice", json={"target": f"mine:{mine}", "picture_id": pic, "everyone": True}
        ).status_code
        == 403
    )


def test_my_cover_for_a_comic(root, kid):
    connect(root)
    r = upload(root, f"kavita:{SAGA}", jpeg())
    assert r.status_code == 200, r.text
    assert root.get(f"/api/comics/series/{SAGA}").json()["cover"] == r.json()["picture"]
    every = root.get("/api/all?limit=200").json()["items"]
    assert next(c for c in every if str(c["id"]) == str(SAGA))["cover"] == r.json()["picture"]
    assert upload(root, "kavita:999999", jpeg()).status_code == 404
    assert upload(kid, f"kavita:{SAGA}", jpeg()).status_code == 403  # comics aren't on for the kid
