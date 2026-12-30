"""A stand-in Navidrome: the Subsonic API calls Bookend makes, with made-up
music, checked the way Navidrome checks a signed request."""

from __future__ import annotations

import hashlib
import re

import httpx

URL = "http://navidrome.test"
USER, PASSWORD = "bookend", "music password 1"

OWLS, VALE = "ar-1", "ar-2"
NIGHT, LOUD, BOATS = "al-1", "al-2", "al-3"
SONG_BYTES = bytes(range(256)) * 40  # 10 KB of "audio"


def _song(sid, title, album_id, album, track, explicit="", artist="The Quiet Owls", artist_id=OWLS):
    return {
        "id": sid,
        "title": title,
        "album": album,
        "albumId": album_id,
        "artist": artist,
        "artistId": artist_id,
        "track": track,
        "discNumber": 1,
        "duration": 180 + track,
        "coverArt": album_id,
        "contentType": "audio/mpeg",
        "suffix": "mp3",
        "explicitStatus": explicit,
    }


class FakeNavidrome:
    def __init__(self):
        self.songs = {
            "s-1": _song("s-1", "Moth Lanterns", NIGHT, "Night Garden", 1, "clean"),
            "s-2": _song("s-2", "Fern Hour", NIGHT, "Night Garden", 2, "clean"),
            "s-3": _song("s-3", "Static Bloom", LOUD, "Loud Hours", 1, "explicit"),
            "s-4": _song("s-4", "Quiet Part", LOUD, "Loud Hours", 2, "clean"),
            "s-5": _song("s-5", "Folded Sails", BOATS, "Paper Boats", 1, "", "Mira Vale", VALE),
        }
        self.albums = {
            NIGHT: {
                "id": NIGHT,
                "name": "Night Garden",
                "artist": "The Quiet Owls",
                "artistId": OWLS,
                "year": 2021,
                "coverArt": NIGHT,
                "explicitStatus": "clean",
                "created": "2026-01-02T00:00:00Z",
            },
            LOUD: {
                "id": LOUD,
                "name": "Loud Hours",
                "artist": "The Quiet Owls",
                "artistId": OWLS,
                "year": 2023,
                "coverArt": LOUD,
                "explicitStatus": "explicit",
                "created": "2026-03-04T00:00:00Z",
            },
            BOATS: {
                "id": BOATS,
                "name": "Paper Boats",
                "artist": "Mira Vale",
                "artistId": VALE,
                "year": 2019,
                "coverArt": BOATS,
                "explicitStatus": "",
                "created": "2026-02-03T00:00:00Z",
            },
        }
        self.artists = {
            OWLS: {"id": OWLS, "name": "The Quiet Owls", "albumCount": 2, "coverArt": OWLS},
            VALE: {"id": VALE, "name": "Mira Vale", "albumCount": 1, "coverArt": VALE},
        }
        self.playlists = {
            "pl-1": {"id": "pl-1", "name": "Road trip", "owner": USER, "songs": ["s-1", "s-3", "s-5"]}
        }
        self.scrobbles: list[tuple[str, str]] = []
        self.calls: list[tuple[str, dict]] = []  # (view, params without the signature)
        self.down = False
        self.transport = httpx.MockTransport(self.handle)

    def _album(self, aid: str, with_songs: bool = False) -> dict:
        a = dict(self.albums[aid])
        songs = [s for s in self.songs.values() if s["albumId"] == aid]
        a.update({"songCount": len(songs), "duration": sum(s["duration"] for s in songs)})
        if with_songs:
            a["song"] = sorted(songs, key=lambda s: s["track"])
        return a

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        params = dict(request.url.params)
        view = request.url.path.removeprefix("/rest/").removesuffix(".view")
        self.calls.append((view, {k: v for k, v in params.items() if k not in ("t", "s")}))
        # Reviewed (CodeQL weak-sensitive-data-hashing): the tests' stand-in Navidrome checks a
        # made-up password the way Subsonic's own sign-in scheme does (md5 of it and the salt).
        # codeql[py/weak-sensitive-data-hashing]
        token = hashlib.md5((PASSWORD + params.get("s", "")).encode()).hexdigest()  # noqa: S324
        if params.get("u") != USER or params.get("t") != token or "p" in params:
            return self.fail(40, "Wrong username or password")
        assert params.get("f") == "json" and params.get("c") == "Bookend"

        if view == "ping":
            return self.ok({"type": "navidrome", "serverVersion": "0.66.0", "openSubsonic": True})
        if view == "getArtists":
            letters: dict[str, list] = {}
            for a in self.artists.values():
                letters.setdefault(a["name"][0], []).append(a)
            return self.ok(
                {"artists": {"index": [{"name": k, "artist": v} for k, v in sorted(letters.items())]}}
            )
        if view == "getArtist":
            a = self.artists.get(params.get("id"))
            if a is None:
                return self.fail(70, "Artist not found")
            albums = [self._album(x) for x, al in self.albums.items() if al["artistId"] == a["id"]]
            return self.ok({"artist": {**a, "album": albums}})
        if view == "getAlbumList2":
            albums = [self._album(x) for x in self.albums]
            kind = params["type"]
            if kind == "newest":
                albums.sort(key=lambda a: a["created"], reverse=True)
            else:
                albums.sort(key=lambda a: a["name"])
            offset, size = int(params.get("offset", 0)), int(params.get("size", 10))
            return self.ok({"albumList2": {"album": albums[offset : offset + size]}})
        if view == "getAlbum":
            if params.get("id") not in self.albums:
                return self.fail(70, "Album not found")
            return self.ok({"album": self._album(params["id"], with_songs=True)})
        if view == "getSong":
            s = self.songs.get(params.get("id"))
            return self.ok({"song": s}) if s else self.fail(70, "Song not found")
        if view == "getPlaylists":
            out = [
                {
                    "id": p["id"],
                    "name": p["name"],
                    "owner": p["owner"],
                    "songCount": len(p["songs"]),
                    "coverArt": p["id"],
                }
                for p in self.playlists.values()
            ]
            return self.ok({"playlists": {"playlist": out}})
        if view == "getPlaylist":
            p = self.playlists.get(params.get("id"))
            if p is None:
                return self.fail(70, "Playlist not found")
            return self.ok(
                {
                    "playlist": {
                        "id": p["id"],
                        "name": p["name"],
                        "songCount": len(p["songs"]),
                        "entry": [self.songs[s] for s in p["songs"]],
                    }
                }
            )
        if view == "search3":
            q = params.get("query", "").casefold()
            return self.ok(
                {
                    "searchResult3": {
                        "artist": [a for a in self.artists.values() if q in a["name"].casefold()],
                        "album": [
                            self._album(x) for x, a in self.albums.items() if q in a["name"].casefold()
                        ],
                        "song": [s for s in self.songs.values() if q in s["title"].casefold()],
                    }
                }
            )
        if view == "getCoverArt":
            return httpx.Response(
                200, content=b"\x89PNG cover " + params["id"].encode(), headers={"content-type": "image/png"}
            )
        if view == "stream":
            if params.get("id") not in self.songs:
                return httpx.Response(404)
            assert params.get("format") == "raw"
            wanted = request.headers.get("range")
            if wanted:
                m = re.fullmatch(r"bytes=(\d+)-(\d*)", wanted)
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else len(SONG_BYTES) - 1
                chunk = SONG_BYTES[start : end + 1]
                return httpx.Response(
                    206,
                    content=chunk,
                    headers={
                        "content-type": "audio/mpeg",
                        "content-range": f"bytes {start}-{end}/{len(SONG_BYTES)}",
                        "accept-ranges": "bytes",
                    },
                )
            return httpx.Response(
                200, content=SONG_BYTES, headers={"content-type": "audio/mpeg", "accept-ranges": "bytes"}
            )
        if view == "scrobble":
            self.scrobbles.append((params["id"], params.get("submission", "true")))
            return self.ok({})
        return self.fail(0, f"Unknown call {view}")

    @staticmethod
    def ok(body: dict) -> httpx.Response:
        return httpx.Response(200, json={"subsonic-response": {"status": "ok", "version": "1.16.1", **body}})

    @staticmethod
    def fail(code: int, message: str) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "subsonic-response": {
                    "status": "failed",
                    "version": "1.16.1",
                    "error": {"code": code, "message": message},
                }
            },
        )
