"""A small stand-in for Kavita v0.9.1, with what Bookend asks of it."""

from __future__ import annotations

import json

import httpx

KEY = "kavitaKey12345678"
COMICS_LIB, MANGA_LIB, NOVELS_LIB = 1, 2, 3
SAGA, AKIRA, NOVEL = 10, 20, 30
LOOSE, SPECIAL = -100000, 100000


def _chapter(cid, number, pages, sort, *, special=False, title=None, title_name=""):
    return {
        "id": cid,
        "range": str(number) if number != LOOSE else str(LOOSE),
        "minNumber": number,
        "maxNumber": number,
        "sortOrder": sort,
        "title": title or str(number),
        "titleName": title_name,
        "isSpecial": special,
        "pages": pages,
    }


class FakeKavita:
    def __init__(self):
        self.libraries = [
            {"id": COMICS_LIB, "name": "Comics", "type": 1},
            {"id": MANGA_LIB, "name": "Manga", "type": 0},
            {"id": NOVELS_LIB, "name": "Light Novels", "type": 4},
        ]
        self.series = {
            SAGA: {"id": SAGA, "name": "Saga", "localizedName": "", "libraryId": COMICS_LIB, "pages": 66},
            AKIRA: {
                "id": AKIRA,
                "name": "Akira",
                "localizedName": "AKIRA",
                "libraryId": MANGA_LIB,
                "pages": 40,
            },
            NOVEL: {"id": NOVEL, "name": "Some Novel", "libraryId": NOVELS_LIB, "pages": 10},
        }
        self.volumes = {
            SAGA: [
                # Kavita lists specials and loose chapters in their own volumes.
                {
                    "id": 103,
                    "minNumber": SPECIAL,
                    "name": "100000",
                    "chapters": [
                        _chapter(
                            1003, LOOSE, 10, 0, special=True, title="Saga Annual", title_name="Saga Annual"
                        ),
                    ],
                },
                {
                    "id": 101,
                    "minNumber": LOOSE,
                    "name": "-100000",
                    "chapters": [
                        _chapter(1002, 2, 28, 2),
                        _chapter(1001, 1, 28, 1, title_name="The Beginning"),
                    ],
                },
            ],
            AKIRA: [
                {"id": 202, "minNumber": 2, "name": "2", "chapters": [_chapter(2002, LOOSE, 20, 0)]},
                {"id": 201, "minNumber": 1, "name": "1", "chapters": [_chapter(2001, LOOSE, 20, 0)]},
            ],
            NOVEL: [{"id": 301, "minNumber": 1, "name": "1", "chapters": [_chapter(3001, 1, 10, 1)]}],
        }
        self.chapter_series = {
            ch["id"]: sid for sid, vols in self.volumes.items() for v in vols for ch in v["chapters"]
        }
        # Kavita 0.8+ collections (AppUserCollectionDto) and their series, in order.
        self.collections = [
            {
                "id": 5,
                "title": "Space Comics",
                "summary": "Stars.",
                "promoted": True,
                "itemCount": 2,
                "owner": "admin",
            },
        ]
        self.collection_series_ids = {5: [SAGA, AKIRA]}
        # Kavita's AgeRating numbers (services/ratings.KAVITA); a series not
        # here is Unknown (0).
        self.age_ratings = {SAGA: 12, AKIRA: 8}
        # Genres and tags per series (Kavita's series metadata).
        self.metadata: dict[int, dict] = {}
        self.down = False
        self.calls: list[tuple[str, str, dict]] = []
        self.transport = httpx.MockTransport(self.handle)

    def _library_type(self, sid):
        lib = self.series[sid]["libraryId"]
        return next(x["type"] for x in self.libraries if x["id"] == lib)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        path, params = request.url.path, dict(request.url.params)
        self.calls.append((request.method, path, params))
        if request.headers.get("x-api-key") != KEY:
            return httpx.Response(401)

        if path == "/api/Library/libraries":
            return httpx.Response(200, json=self.libraries)

        if path == "/api/Series/v2" and request.method == "POST":
            body = json.loads(request.content)
            statement = body["statements"][0]
            assert (statement["comparison"], statement["field"]) == (0, 19)
            lib = int(statement["value"])
            found = [s for s in self.series.values() if s["libraryId"] == lib]
            for more in body["statements"][1:]:
                assert (more["comparison"], more["field"]) == (0, 4)  # age rating is
                found = [s for s in found if self.age_ratings.get(s["id"], 0) == int(more["value"])]
            sort = body["sortOptions"]
            found.sort(key=lambda s: s["name"], reverse=not sort["isAscending"])
            page, size = int(params.get("PageNumber", 1)), int(params.get("PageSize", 0)) or len(found) or 1
            chunk = found[(page - 1) * size : page * size]
            paging = {
                "currentPage": page,
                "itemsPerPage": size,
                "totalItems": len(found),
                "totalPages": max(1, -(-len(found) // size)),
            }
            return httpx.Response(200, json=chunk, headers={"Pagination": json.dumps(paging)})

        if path.startswith("/api/Series/") and path.split("/")[-1].isdigit():
            sid = int(path.split("/")[-1])
            return httpx.Response(200, json=self.series[sid]) if sid in self.series else httpx.Response(404)

        if path == "/api/Series/metadata":
            sid = int(params["seriesId"])
            if sid not in self.series:
                return httpx.Response(404)
            meta = self.metadata.get(sid, {})
            return httpx.Response(
                200,
                json={"seriesId": sid, "genres": meta.get("genres", []), "tags": meta.get("tags", [])},
            )

        if path == "/api/Series/volumes":
            sid = int(params["seriesId"])
            return httpx.Response(200, json=self.volumes[sid]) if sid in self.volumes else httpx.Response(404)

        if path == "/api/Reader/chapter-info":
            cid = int(params["chapterId"])
            sid = self.chapter_series.get(cid)
            if sid is None:
                return httpx.Response(404)
            ch = next(c for v in self.volumes[sid] for c in v["chapters"] if c["id"] == cid)
            return httpx.Response(
                200,
                json={
                    "seriesId": sid,
                    "seriesName": self.series[sid]["name"],
                    "libraryId": self.series[sid]["libraryId"],
                    "libraryType": self._library_type(sid),
                    "pages": ch["pages"],
                    "chapterTitle": ch["title"],
                    "chapterNumber": ch["range"],
                },
            )

        if path == "/api/Reader/image":
            if params.get("apiKey") != KEY:
                return httpx.Response(400)
            cid = int(params["chapterId"])
            if cid not in self.chapter_series:
                return httpx.Response(404)
            return httpx.Response(
                200, content=f"page-{cid}-{params['page']}".encode(), headers={"content-type": "image/webp"}
            )

        if path == "/api/Collection":
            return httpx.Response(200, json=self.collections)
        if path == "/api/Series/series-by-collection":
            ids = self.collection_series_ids.get(int(params["collectionId"]), [])
            found = [self.series[i] for i in ids]
            paging = {"currentPage": 1, "itemsPerPage": 100, "totalItems": len(found), "totalPages": 1}
            return httpx.Response(200, json=found, headers={"Pagination": json.dumps(paging)})
        if path in ("/api/Image/series-cover", "/api/Image/chapter-cover", "/api/Image/collection-cover"):
            return httpx.Response(200, content=b"cover", headers={"content-type": "image/png"})

        if path == "/api/Search/search":
            q = params.get("queryString", "").lower()
            hits = [
                {"seriesId": s["id"], "name": s["name"], "libraryId": s["libraryId"]}
                for s in self.series.values()
                if q in s["name"].lower()
            ]
            return httpx.Response(200, json={"series": hits, "chapters": []})

        return httpx.Response(404)
