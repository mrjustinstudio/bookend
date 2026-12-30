"""The podcast half of the fake Audiobookshelf: two podcasts in the podcast
library, their episodes, each person's place in them, and episode listening
sessions, in the shapes Audiobookshelf 2.38 answers with (its Podcast and
PodcastEpisode models' old JSON)."""

from __future__ import annotations

import json
import time

import httpx

SCIENCE, LATE = "item-pod-science", "item-pod-late"
NOW_MS = int(time.time() * 1000)
DAY_MS = 86_400_000


def _episode(item_id: str, ep_id: str, title: str, *, days_ago: float, duration: float, ino: str) -> dict:
    published = NOW_MS - int(days_ago * DAY_MS)
    audio = {
        "index": 1,
        "ino": ino,
        "duration": duration,
        "mimeType": "audio/mpeg",
        "metadata": {"filename": f"{ep_id}.mp3", "size": 1024},
    }
    return {
        "libraryItemId": item_id,
        "podcastId": f"pod-{item_id}",
        "id": ep_id,
        "index": None,
        "season": "1",
        "episode": ep_id[-1],
        "episodeType": "full",
        "title": title,
        "subtitle": "",
        "description": f"<p>All about <b>{title}</b>.</p><p>Second &amp; last part.</p>",
        "enclosure": {"url": f"https://feeds.example/{ep_id}.mp3", "type": "audio/mpeg", "length": "1024"},
        "guid": ep_id,
        "pubDate": "",
        "chapters": [],
        "audioFile": audio,
        "publishedAt": published,
        "addedAt": published + 3600_000,
        "updatedAt": published + 3600_000,
    }


def _expanded_episode(ep: dict) -> dict:
    audio = ep["audioFile"]
    return {
        **ep,
        "audioTrack": {
            **audio,
            "startOffset": 0,
            "title": audio["metadata"]["filename"],
            "contentUrl": f"/api/items/{ep['libraryItemId']}/file/{audio['ino']}",
        },
        "size": audio["metadata"]["size"],
        "duration": audio["duration"],
    }


def _podcast(item_id: str, library_id: str, title: str, author: str, *, explicit: bool, genres, episodes):
    return {
        "id": item_id,
        "libraryId": library_id,
        "mediaType": "podcast",
        "addedAt": 1_765_000_000_000,
        "updatedAt": 1_765_000_000_222,
        "media": {
            "id": f"pod-{item_id}",
            "metadata": {
                "title": title,
                "author": author,
                "description": f"<p>The {title} show.</p>",
                "releaseDate": None,
                "genres": list(genres),
                "feedUrl": f"https://feeds.example/{item_id}.xml?token=secret",
                "imageUrl": None,
                "itunesPageUrl": None,
                "itunesId": None,
                "itunesArtistId": None,
                "explicit": explicit,
                "language": "en",
                "type": "episodic",
            },
            "coverPath": "/metadata/pod.jpg",
            "tags": [],
            "episodes": episodes,
        },
    }


class FakePodcasts:
    def __init__(self, library_id: str):
        self.library_id = library_id
        self.items = {
            SCIENCE: _podcast(
                SCIENCE,
                library_id,
                "Science Hour",
                "Sam Lee",
                explicit=False,
                genres=["Science", "Kids & Family"],
                episodes=[
                    _episode(SCIENCE, "ep-s1", "Stars", days_ago=60, duration=1800.0, ino="501"),
                    _episode(SCIENCE, "ep-s2", "Comets", days_ago=3, duration=1200.0, ino="502"),
                ],
            ),
            LATE: _podcast(
                LATE,
                library_id,
                "Late Night Talk",
                "Pat Jones",
                explicit=True,
                genres=["Comedy"],
                episodes=[_episode(LATE, "ep-l1", "Opening night", days_ago=1, duration=3600.0, ino="601")],
            ),
        }
        self.batch_calls: list[list[dict]] = []
        self.has_batch = True

    # --- what tests look at --------------------------------------------------------

    def place(self, progress: dict, item_id: str, ep_id: str) -> dict | None:
        return progress.get(f"{item_id}/{ep_id}")

    # --- answers -----------------------------------------------------------------

    def _minified(self, item: dict) -> dict:
        media = item["media"]
        md = dict(media["metadata"], titleIgnorePrefix=media["metadata"]["title"])
        return {
            **{k: v for k, v in item.items() if k != "media"},
            "media": {
                "id": media["id"],
                "metadata": md,
                "coverPath": media["coverPath"],
                "tags": media["tags"],
                "numEpisodes": len(media["episodes"]),
                "size": 2048,
            },
        }

    def _expanded(self, item: dict) -> dict:
        media = item["media"]
        return {**item, "media": {**media, "episodes": [_expanded_episode(e) for e in media["episodes"]]}}

    def _progress_entry(self, progress: dict, item_id: str, ep_id: str) -> dict:
        return progress.setdefault(
            f"{item_id}/{ep_id}",
            {
                "id": f"mp-{item_id}-{ep_id}",
                "libraryItemId": item_id,
                "episodeId": ep_id,
                "duration": 0,
                "progress": 0,
                "currentTime": 0,
                "isFinished": False,
                "ebookProgress": 0,
                "lastUpdate": int(time.time() * 1000),
            },
        )

    def _update(self, progress: dict, item_id: str, ep_id: str, body: dict) -> None:
        p = self._progress_entry(progress, item_id, ep_id)
        if "isFinished" in body:
            was = p["isFinished"]
            p["isFinished"] = bool(body["isFinished"])
            if p["isFinished"]:
                p["progress"] = 1
            elif was:
                p["progress"], p["currentTime"] = 0, 0
        for key in ("currentTime", "duration"):
            if key in body:
                p[key] = body[key]
        if "progress" in body and "isFinished" not in body:
            p["progress"] = body["progress"]
        p["lastUpdate"] = int(time.time() * 1000)

    def _episode(self, item: dict, ep_id: str) -> dict | None:
        return next((e for e in item["media"]["episodes"] if e["id"] == ep_id), None)

    def play(self, library, request: httpx.Request, user_id: str, item: dict, ep_id: str) -> httpx.Response:
        ep = self._episode(item, ep_id)
        if ep is None:
            return httpx.Response(404, text="Episode not found")
        library.play_bodies.append(json.loads(request.content or b"{}"))
        library._session_n += 1
        sid = f"play-{library._session_n}"
        p = library.progress[user_id].get(f"{item['id']}/{ep_id}") or {}
        start = 0 if p.get("isFinished") else p.get("currentTime", 0)
        track = _expanded_episode(ep)["audioTrack"]
        library.sessions[sid] = {"user": user_id, "item": item["id"], "episode": ep_id, "converted": False}
        return httpx.Response(
            200,
            json={
                "id": sid,
                "userId": user_id,
                "libraryItemId": item["id"],
                "episodeId": ep_id,
                "mediaType": "podcast",
                "displayTitle": ep["title"],
                "displayAuthor": item["media"]["metadata"]["author"],
                "duration": ep["audioFile"]["duration"],
                "playMethod": 0,
                "startTime": start,
                "currentTime": start,
                "chapters": [],
                "audioTracks": [track],
                "libraryItem": self._expanded(item),
            },
        )

    def handle(self, library, request: httpx.Request, user_id: str) -> httpx.Response | None:
        """Answer a podcast call, or None for the rest of the fake to answer."""
        path, method = request.url.path, request.method
        parts = path.strip("/").split("/")
        progress = library.progress[user_id]
        sees = library._can_see(user_id, self.library_id)

        if parts[:3] == ["api", "libraries", self.library_id] and len(parts) == 4:
            if not sees:
                return httpx.Response(403)
            shows = sorted(self.items.values(), key=lambda i: i["media"]["metadata"]["title"])
            if parts[3] == "items" and method == "GET":
                return httpx.Response(
                    200, json={"results": [self._minified(i) for i in shows], "total": len(shows), "limit": 0}
                )
            if parts[3] == "recent-episodes" and method == "GET":
                limit = int(request.url.params.get("limit") or 0)
                eps = []
                for item in shows:
                    for e in item["media"]["episodes"]:
                        if (progress.get(f"{item['id']}/{e['id']}") or {}).get("isFinished"):
                            continue
                        podcast = {k: v for k, v in item["media"].items() if k != "episodes"}
                        eps.append(
                            {
                                **_expanded_episode(e),
                                "podcast": {**podcast, "episodes": []},
                                "libraryId": self.library_id,
                            }
                        )
                eps.sort(key=lambda e: -(e["publishedAt"] or 0))
                return httpx.Response(
                    200, json={"episodes": eps[:limit] if limit else eps, "limit": limit, "page": 0}
                )
            return None

        if method == "GET" and path == "/api/me/items-in-progress":
            out = []
            for p in sorted(progress.values(), key=lambda v: -v.get("lastUpdate", 0)):
                if p.get("isFinished") or not p.get("currentTime"):
                    continue
                if p.get("episodeId"):
                    item = self.items.get(p["libraryItemId"])
                    if item is None or not sees:
                        continue
                    ep = self._episode(item, p["episodeId"])
                    out.append(
                        {**self._minified(item), "recentEpisode": ep, "progressLastUpdate": p["lastUpdate"]}
                    )
                elif p["libraryItemId"] in library.items:  # a book, which the podcast code passes over
                    out.append({"id": p["libraryItemId"], "mediaType": "book", "media": {}})
            return httpx.Response(200, json={"libraryItems": out})

        if method == "PATCH" and path == "/api/me/progress/batch/update":
            if not self.has_batch:
                return httpx.Response(404, text="Not found")
            body = json.loads(request.content)
            self.batch_calls.append(body)
            for one in body:
                item = self.items.get(one["libraryItemId"])
                if item and sees and self._episode(item, one["episodeId"]):
                    self._update(progress, one["libraryItemId"], one["episodeId"], one)
            return httpx.Response(200, text="OK")

        if parts[:3] == ["api", "me", "progress"] and len(parts) == 5 and parts[3] in self.items:
            item_id, ep_id = parts[3], parts[4]
            if self._episode(self.items[item_id], ep_id) is None:
                return httpx.Response(404, text="Episode not found")
            if method == "PATCH":
                self._update(progress, item_id, ep_id, json.loads(request.content))
                return httpx.Response(200, text="OK")
            p = progress.get(f"{item_id}/{ep_id}")
            return httpx.Response(200, json=p) if p else httpx.Response(404)

        if parts[:2] == ["api", "items"] and len(parts) >= 3 and parts[2] in self.items:
            item = self.items[parts[2]]
            if not sees:
                return httpx.Response(403)
            if len(parts) == 3 and method == "GET":
                return httpx.Response(200, json=self._expanded(item))
            if parts[3:4] == ["play"] and len(parts) == 5 and method == "POST":
                return self.play(library, request, user_id, item, parts[4])
            if parts[3:] == ["play"] and method == "POST":
                return httpx.Response(400, text="Use the episode route")
            if parts[3:4] == ["file"] and len(parts) == 5 and method == "GET":
                if not any(e["audioFile"]["ino"] == parts[4] for e in item["media"]["episodes"]):
                    return httpx.Response(404)
                return library.audio(request)
            if parts[3:] == ["cover"]:
                return httpx.Response(200, content=b"\x89pod-cover", headers={"content-type": "image/jpeg"})
            return httpx.Response(404)
        return None
