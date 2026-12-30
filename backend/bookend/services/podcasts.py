"""Podcasts: Audiobookshelf's podcast libraries, for everyone an admin lets
hear them (the "podcasts" kind, services/limits.py).

- ``home`` is the Podcasts page: episodes you're partway through, the newest
  episodes, and every show, each with how many new episodes it has.
- ``show`` is one podcast: what it's about and all its episodes, with your
  place in each.
- Episodes play in the same player as books, through Audiobookshelf's
  listening sessions (services/playback.py), so the place in each episode is
  kept on every device. ``finished`` marks episodes played or not played.

An episode is new while you haven't started it and it came out in the last
two weeks. A podcast is rated by its feed's explicit flag and its genres
and tags (services/ratings.py, kind "podcast"); a show rated above
someone's highest rating is hidden from them with all its episodes.
"""

from __future__ import annotations

import html
import re
import time
from typing import Any

from ..words import tr
from . import limits as limits_
from . import versions
from .abs import AbsClient, AbsError
from .library import cover_url, present

NEW_DAYS = 14
# How many of each library's newest episodes the Podcasts page reads.
LATEST_ASK = 100
LATEST_SHOWN = 30
CONTINUE_ASK = 50
SUMMARY = 240
DESCRIPTION = 6000
KEEP_SECONDS = 120.0
SORTS = ("newest", "oldest")
_shows = versions.TimedCache(KEEP_SECONDS)

_TAG = re.compile(r"<[^>]*>")
_BREAK = re.compile(r"<\s*(br|/p|/div|/li|/h[1-6])\s*/?\s*>", re.I)


def forget(account_id: int | None = None) -> None:
    _shows.drop(account_id)


def plain(text: Any, limit: int = DESCRIPTION) -> str:
    """A podcast's description (often HTML from its feed) as plain text."""
    if not isinstance(text, str):
        return ""
    out = html.unescape(_TAG.sub("", _BREAK.sub("\n", text)))
    out = "\n".join(" ".join(line.split()) for line in out.splitlines())
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    if len(out) > limit:
        out = out[: limit - 1].rstrip() + "…"
    return out


def podcast_libraries(abs_: AbsClient) -> list[dict]:
    """The podcast libraries Audiobookshelf lets this person see."""
    data = abs_.get("/api/libraries") or {}
    return [
        {"id": lib["id"], "name": lib.get("name") or "Podcasts"}
        for lib in data.get("libraries") or []
        if lib.get("mediaType") == "podcast" and lib.get("id")
    ]


def _limits(abs_: AbsClient) -> limits_.Limits | None:
    return limits_.of(abs_)


def may_hear(abs_: AbsClient, item: dict) -> bool:
    limits = _limits(abs_)
    return limits is None or limits.podcast(item["id"], item)


def show_items(abs_: AbsClient, account_id: int) -> list[dict]:
    """Every podcast the person may hear, A to Z (kept a while)."""
    limits = _limits(abs_)
    key = (account_id, limits.key if limits else None)
    kept = _shows.get(key)
    if kept is not None:
        return kept
    out = []
    for lib in podcast_libraries(abs_):
        data = abs_.get(f"/api/libraries/{lib['id']}/items", limit=0, minified=1, sort="media.metadata.title")
        for item in (data or {}).get("results") or []:
            if (
                present(item)
                and limits_.is_podcast({"mediaType": "podcast", **item})
                and may_hear(abs_, item)
            ):
                out.append({**item, "libraryId": item.get("libraryId") or lib["id"]})
    _shows.put(key, out)
    return out


def episode_progress(abs_: AbsClient) -> dict[tuple[str, str], dict]:
    """The person's place in every episode, by (podcast, episode)."""
    data = abs_.get("/api/me/progress") or {}
    out = {}
    for p in data.get("mediaProgress") or []:
        if p.get("libraryItemId") and p.get("episodeId"):
            out[(str(p["libraryItemId"]), str(p["episodeId"]))] = p
    return out


def _progress(p: dict | None, duration: float) -> dict | None:
    if not p:
        return None
    current = float(p.get("currentTime") or 0)
    fraction = float(p.get("progress") or 0) or (min(1.0, current / duration) if duration else 0.0)
    return {
        "fraction": 1.0 if p.get("isFinished") else fraction,
        "current_time": current,
        "finished": bool(p.get("isFinished")),
        "last_update": p.get("lastUpdate"),
    }


def show_card(item: dict, new: int = 0) -> dict:
    media = item.get("media") or {}
    md = media.get("metadata") or {}
    count = media.get("numEpisodes")
    if count is None:
        count = len(media.get("episodes") or [])
    return {
        "id": item["id"],
        "library_id": item.get("libraryId"),
        "title": md.get("title") or "Untitled",
        "author": md.get("author") or None,
        "cover": cover_url(item),
        "explicit": bool(md.get("explicit")),
        "genres": [g for g in md.get("genres") or [] if isinstance(g, str)],
        "episodes": int(count or 0),
        "new": new,
        "added_at": item.get("addedAt"),
    }


def _published(ep: dict) -> int:
    return int(ep.get("publishedAt") or ep.get("addedAt") or 0)


def episode_card(ep: dict, show: dict, progress: dict[tuple[str, str], dict], *, now_ms: int) -> dict:
    """One episode, with the person's place in it. ``show``: its podcast's card."""
    audio = ep.get("audioFile") or ep.get("audioTrack") or {}
    duration = float(ep.get("duration") or audio.get("duration") or 0)
    place = _progress(progress.get((show["id"], str(ep.get("id")))), duration)
    started = bool(place and (place["finished"] or place["current_time"] > 0))
    published = _published(ep)
    return {
        "id": str(ep["id"]),
        "show_id": show["id"],
        "show": show["title"],
        "author": show["author"],
        "cover": show["cover"],
        "title": ep.get("title") or "Untitled",
        "summary": plain(ep.get("subtitle") or ep.get("description"), SUMMARY),
        "season": str(ep.get("season") or "") or None,
        "episode": str(ep.get("episode") or "") or None,
        "type": ep.get("episodeType") or "full",
        "published_at": published or None,
        "duration": duration,
        "progress": place,
        "new": not started and published >= now_ms - NEW_DAYS * 86_400_000,
    }


def _now_ms() -> int:
    return int(time.time() * 1000)


def home(abs_: AbsClient, account_id: int) -> dict:
    """The Podcasts page."""
    libraries = podcast_libraries(abs_)
    if not libraries:
        return {"libraries": [], "continue": [], "latest": [], "shows": []}
    items = show_items(abs_, account_id)
    cards = {i["id"]: show_card(i) for i in items}
    progress = episode_progress(abs_)
    now = _now_ms()

    latest: list[dict] = []
    for lib in libraries:
        data = abs_.get(f"/api/libraries/{lib['id']}/recent-episodes", limit=LATEST_ASK, page=0) or {}
        for ep in data.get("episodes") or []:
            show = cards.get(str(ep.get("libraryItemId")))
            if show and ep.get("id"):
                latest.append(episode_card(ep, show, progress, now_ms=now))
    latest.sort(key=lambda e: -(e["published_at"] or 0))
    for e in latest:
        if e["new"]:
            cards[e["show_id"]]["new"] += 1

    going: list[dict] = []
    data = abs_.get("/api/me/items-in-progress", limit=CONTINUE_ASK) or {}
    for item in data.get("libraryItems") or []:
        ep = item.get("recentEpisode")
        show = cards.get(str(item.get("id")))
        if not show or not isinstance(ep, dict) or not ep.get("id"):
            continue
        card = episode_card(ep, show, progress, now_ms=now)
        if card["progress"] and not card["progress"]["finished"] and card["progress"]["current_time"] > 0:
            going.append(card)
    going.sort(key=lambda e: -((e["progress"] or {}).get("last_update") or 0))

    return {
        "libraries": libraries,
        "continue": going,
        "latest": latest[:LATEST_SHOWN],
        "shows": list(cards.values()),
    }


def _show_item(abs_: AbsClient, item_id: str) -> dict:
    item = abs_.get(f"/api/items/{item_id}", expanded=1) or {}
    if not present(item) or not limits_.is_podcast(item):
        raise limits_.hidden()
    if not may_hear(abs_, item):
        limits = _limits(abs_)
        if limits is not None and limits.rated and limits.unrated().podcast(item["id"], item):
            raise limits_.above_rating()
        raise limits_.hidden()
    return item


def show(abs_: AbsClient, item_id: str, *, sort: str = "newest") -> dict:
    """One podcast and all its episodes."""
    item = _show_item(abs_, item_id)
    media = item.get("media") or {}
    md = media.get("metadata") or {}
    progress = episode_progress(abs_)
    now = _now_ms()
    card = show_card(item)
    episodes = [
        episode_card(ep, card, progress, now_ms=now)
        for ep in media.get("episodes") or []
        if isinstance(ep, dict) and ep.get("id")
    ]
    episodes.sort(key=lambda e: e["published_at"] or 0, reverse=sort != "oldest")
    card["new"] = sum(1 for e in episodes if e["new"])
    card["episodes"] = len(episodes)
    return {
        **card,
        "description": plain(md.get("description")),
        "language": md.get("language") or None,
        "serial": md.get("type") == "serial",
        "episode_list": episodes,
    }


def episode(abs_: AbsClient, item_id: str, episode_id: str) -> dict:
    """One episode, with its whole description."""
    item = _show_item(abs_, item_id)
    card = show_card(item)
    for ep in (item.get("media") or {}).get("episodes") or []:
        if isinstance(ep, dict) and str(ep.get("id")) == episode_id:
            out = episode_card(ep, card, episode_progress(abs_), now_ms=_now_ms())
            out["description"] = plain(ep.get("description"))
            return out
    raise limits_.hidden()


def for_saving(abs_: AbsClient, item_id: str, episode_id: str) -> dict:
    """An episode's audio file, for a phone to play with no connection, in
    the same shape as a book's (services/playback.py)."""
    from .playback import _chapters, _file_id, audio_path

    item = _show_item(abs_, item_id)
    card = show_card(item)
    for ep in (item.get("media") or {}).get("episodes") or []:
        if not isinstance(ep, dict) or str(ep.get("id")) != episode_id:
            continue
        audio = ep.get("audioTrack") or ep.get("audioFile") or {}
        ino = _file_id(audio) if audio else None
        if ino is None:
            raise AbsError(tr("This episode has no audio to save."), 409)
        duration = float(ep.get("duration") or audio.get("duration") or 0)
        size = ep.get("size") or (audio.get("metadata") or {}).get("size")
        size = int(size) if isinstance(size, (int, float)) else None
        tracks = [
            {
                "index": 1,
                "file_id": ino,
                "start_offset": 0.0,
                "duration": duration,
                "mime_type": audio.get("mimeType") or "audio/mpeg",
                "size": size,
                "url": audio_path(item_id, ino, episode_id),
            }
        ]
        title = ep.get("title") or "Untitled"
        return {
            "item_id": item_id,
            "episode_id": episode_id,
            "podcast": True,
            "show": card["title"],
            "title": title,
            "author": card["author"] or card["title"],
            "cover": card["cover"],
            "duration": duration,
            "size": size,
            "tracks": tracks,
            "chapters": _chapters({"chapters": ep.get("chapters"), "displayTitle": title}, tracks, duration),
        }
    raise limits_.hidden()


def set_finished(abs_: AbsClient, item_id: str, episode_ids: list[str], finished: bool) -> int:
    """Mark episodes played (or not played); how many."""
    item = _show_item(abs_, item_id)
    known = {
        str(ep.get("id")) for ep in (item.get("media") or {}).get("episodes") or [] if isinstance(ep, dict)
    }
    wanted = [e for e in dict.fromkeys(episode_ids) if e in known]
    if not wanted:
        raise limits_.hidden()
    if len(wanted) == 1:
        abs_.patch(f"/api/me/progress/{item_id}/{wanted[0]}", {"isFinished": finished})
    else:
        try:
            abs_.patch(
                "/api/me/progress/batch/update",
                [{"libraryItemId": item_id, "episodeId": e, "isFinished": finished} for e in wanted],
            )
        except AbsError as e:
            if e.status not in (404, 405):
                raise
            for ep in wanted:  # an Audiobookshelf without the batch route
                abs_.patch(f"/api/me/progress/{item_id}/{ep}", {"isFinished": finished})
    return len(wanted)


def every_show(abs_: AbsClient) -> list[dict]:
    """Every podcast an admin's Audiobookshelf account sees (no limits), for
    the Ratings page."""
    out = []
    for lib in podcast_libraries(abs_):
        data = abs_.get(f"/api/libraries/{lib['id']}/items", limit=0, minified=1, sort="media.metadata.title")
        out += [i for i in (data or {}).get("results") or [] if present(i)]
    return out
