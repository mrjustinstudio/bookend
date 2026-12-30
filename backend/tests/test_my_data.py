"""Export my data (services/my_data.py, studio gap 8): a person downloads
everything Bookend keeps about them, and their own Audiobookshelf progress
and bookmarks, as JSON or zipped CSV. Only their own things, and never a
password, key or sign-in token. Made-up people and books only."""

from __future__ import annotations

import csv
import io
import json
import zipfile

from bookend.db import SessionLocal
from bookend.models import (
    Account,
    ComicProgress,
    EbookBookmark,
    PersonalCollection,
    PersonalCollectionItem,
    Report,
    SignIn,
)
from bookend.services import my_data

from .conftest import client_for
from .fake_library import PHM, RAMA


def _account(db, name: str) -> Account:
    return db.query(Account).filter_by(username=name).one()


def _things(name: str, collection: str, note: str) -> None:
    with SessionLocal() as db:
        a = _account(db, name)
        c = PersonalCollection(account_id=a.id, name=collection, description="", created_at=1_700_000_000)
        db.add(c)
        db.flush()
        db.add(PersonalCollectionItem(collection_id=c.id, source="abs", item_id=PHM, position=1))
        db.add(PersonalCollectionItem(collection_id=c.id, source="kavita", item_id="10", position=2))
        db.add(EbookBookmark(account_id=a.id, item_id=RAMA, location="epubcfi(/6/4!/4/2/1:0)", note=note))
        db.add(
            ComicProgress(
                account_id=a.id, chapter_id=1001, series_id=10, series_name="Lantern Tide", page=4, pages=28
            )
        )
        db.add(
            Report(account_id=a.id, item_id=PHM, title="Project Hail Mary", kind="audio", note=f"=1+1 {note}")
        )
        db.commit()


def test_people_download_only_their_own_things(root, kid, abs_server):
    _things("kid", "Kid's shelf", "kid's note")
    _things("Robin", "Robin's shelf", "Robin's note")
    abs_server.bookmarks["u-kid"] = [
        {"libraryItemId": PHM, "time": 75, "title": "The lab", "createdAt": 1_700_000_000_000}
    ]
    r = kid.get("/api/me/export")
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"].startswith('attachment; filename="bookend-my-data-')
    data = r.json()
    assert data["app"] == "Bookend" and data["account"]["user_name"] == "kid"
    assert [c["name"] for c in data["collections"]] == ["Kid's shelf"]
    assert data["collections"][0]["items"] == [
        {"from": "audiobookshelf", "id": PHM},
        {"from": "kavita", "id": "10"},
    ]
    assert [b["note"] for b in data["ebook_bookmarks"]] == ["kid's note"]
    assert data["comic_places"][0]["page"] == 5  # counted from 1, as people say it
    assert data["audiobookshelf"]["bookmarks"] == [
        {"item_id": PHM, "seconds": 75, "title": "The lab", "made_at": "2023-11-14T22:13:20+00:00"}
    ]
    assert len(data["signed_in_devices"]) >= 1
    text = r.text
    # Nobody else's things, and no secret of any kind.
    assert "Robin" not in text
    with SessionLocal() as db:
        secrets = [
            v
            for s in db.query(SignIn).all()
            for v in (s.token_hash, s.abs_access_token, s.abs_refresh_token)
            if v
        ]
    assert secrets and not any(v in text for v in secrets)
    assert "old-never-expiring-key" not in text and "password" not in text.lower()


def test_the_lists_also_come_as_csv_files(kid):
    _things("kid", "Kid's shelf", "kid's note")
    r = kid.get("/api/me/export.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        names = set(z.namelist())
        assert {
            "bookend-my-data.json",
            "collections.csv",
            "comic_places.csv",
            "problems_reported.csv",
        } <= names
        assert json.loads(z.read("bookend-my-data.json"))["account"]["user_name"] == "kid"
        rows = list(csv.DictReader(io.StringIO(z.read("problems_reported.csv").decode())))
    # A cell that starts like a formula never runs as one.
    assert rows[0]["note"] == "'=1+1 kid's note"


def test_bookends_part_still_comes_when_audiobookshelf_doesnt_answer(kid, abs_server):
    _things("kid", "Kid's shelf", "kid's note")
    abs_server.down = True
    r = kid.get("/api/me/export")
    assert r.status_code == 200, r.text
    assert r.json()["audiobookshelf"] is None and r.json()["collections"][0]["name"] == "Kid's shelf"


def test_signed_out_gets_nothing(app):
    with client_for(app) as anyone:
        assert anyone.get("/api/me/export").status_code == 401
        assert anyone.get("/api/me/export.zip").status_code == 401


def test_times_read_plainly():
    assert my_data._when(0) is None and my_data._when("x") is None
    assert my_data._when(1_700_000_000) == my_data._when(1_700_000_000_000) == "2023-11-14T22:13:20+00:00"
