"""Listening to audiobooks through Audiobookshelf's listening sessions.

- ``start`` asks ABS to open a session. ABS answers with the book's audio
  files (or one converted stream, when the device can't play a file type),
  its chapters, and where the person stopped last, on any device.
- ``save`` reports the place and the time listened every few seconds, so
  ABS's progress and listening stats stay right. ABS forgets open sessions
  when it restarts; then the place is saved straight to the person's
  progress instead.
- ``close`` saves one last time and ends the session.

Podcast episodes play the same way (services/podcasts.py starts them); their
place is kept per episode.

Audio addresses point at Bookend (see api/playback.py), never at ABS.
"""

from __future__ import annotations

import re
from typing import Any

from .. import __version__
from ..words import tr
from .abs import AbsClient, AbsError
from .library import card, cover_url, progress_out

# ABS's ways of playing a book (its PlayMethod numbers).
DIRECT_PLAY, DIRECT_STREAM, TRANSCODE = 0, 1, 2
# File ids (ABS's "ino") and converted-stream file names Bookend passes on.
FILE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
STREAM_FILE = re.compile(r"^[A-Za-z0-9_-]{1,64}\.(m3u8|ts)$")
HLS_TYPE = "application/vnd.apple.mpegurl"


class NothingToPlay(AbsError):
    def __init__(self):
        super().__init__(tr("This book has no audio to play."), 409)


def device_info(*, device_id: str, device_name: str | None) -> dict:
    """What ABS shows about the device in its sessions and stats. ABS closes
    a device's open session when the same device starts another one."""
    info = {"deviceId": device_id, "clientName": "Bookend", "clientVersion": __version__}
    if device_name:
        info["deviceName"] = device_name
    return info


def _file_id(track: dict) -> str | None:
    ino = track.get("ino")
    if not ino:
        # contentUrl is /api/items/<item>/file/<ino>
        ino = str(track.get("contentUrl") or "").rstrip("/").rsplit("/", 1)[-1]
    ino = str(ino)
    return ino if FILE_ID.match(ino) else None


def audio_path(item_id: str, ino: str, episode_id: str | None = None) -> str:
    """Where Bookend hands out an item's audio file: a book's, or a podcast's
    (checked as podcasts, not audiobooks)."""
    if episode_id:
        return f"/api/podcasts/shows/{item_id}/audio/{ino}"
    return f"/api/items/{item_id}/audio/{ino}"


def progress_path(item_id: str, episode_id: str | None = None) -> str:
    return f"/api/me/progress/{item_id}" + (f"/{episode_id}" if episode_id else "")


def _tracks(session: dict, item_id: str, converted: bool) -> list[dict]:
    raw = session.get("audioTracks") or []
    if converted:
        name = str((raw[0] if raw else {}).get("contentUrl") or "").rsplit("/", 1)[-1]
        if not STREAM_FILE.match(name):
            raise AbsError(tr("Audiobookshelf's converted stream has an address Bookend doesn't know."))
        return [
            {
                "index": 1,
                "start_offset": 0.0,
                "duration": float(session.get("duration") or 0),
                "mime_type": HLS_TYPE,
                "url": f"/api/play/{session['id']}/stream/{name}",
            }
        ]
    tracks = []
    for t in sorted(raw, key=lambda t: float(t.get("startOffset") or 0)):
        ino = _file_id(t)
        if ino is None:
            raise AbsError(tr("Audiobookshelf sent an audio file Bookend can't name."))
        tracks.append(
            {
                "index": int(t.get("index") or len(tracks) + 1),
                "start_offset": float(t.get("startOffset") or 0),
                "duration": float(t.get("duration") or 0),
                "mime_type": t.get("mimeType") or "audio/mpeg",
                "url": audio_path(item_id, ino, session.get("episodeId")),
            }
        )
    return tracks


def _chapters(session: dict, tracks: list[dict], duration: float) -> list[dict]:
    chapters = [
        {"start": float(c.get("start") or 0), "end": float(c.get("end") or 0), "title": c.get("title") or ""}
        for c in session.get("chapters") or []
    ]
    chapters = [c for c in chapters if c["end"] > c["start"]]
    if chapters:
        chapters.sort(key=lambda c: c["start"])
        for n, c in enumerate(chapters, 1):
            c["title"] = c["title"] or f"Chapter {n}"
        return chapters
    # No chapters: each file is one, or the whole book is one.
    if len(tracks) > 1:
        return [
            {"start": t["start_offset"], "end": t["start_offset"] + t["duration"], "title": f"Part {n}"}
            for n, t in enumerate(tracks, 1)
        ]
    return [{"start": 0.0, "end": duration, "title": session.get("displayTitle") or "Book"}]


def session_out(session: dict) -> dict:
    """ABS's session in Bookend's own shape."""
    item_id = session.get("libraryItemId") or ""
    if not FILE_ID.match(item_id) or not FILE_ID.match(str(session.get("id") or "")):
        raise AbsError(tr("Audiobookshelf's listening session is missing its ids."))
    converted = session.get("playMethod") == TRANSCODE
    tracks = _tracks(session, item_id, converted)
    duration = float(session.get("duration") or 0) or sum(t["duration"] for t in tracks)
    item = session.get("libraryItem") or {"id": item_id, "media": {}}
    out = {
        "session_id": session["id"],
        "item_id": item_id,
        "title": session.get("displayTitle") or "",
        "author": session.get("displayAuthor") or "",
        "cover": cover_url(item) if item.get("id") else None,
        "duration": duration,
        "start_time": float(session.get("currentTime") or session.get("startTime") or 0),
        "converted": converted,
        "tracks": tracks,
        "chapters": _chapters(session, tracks, duration),
    }
    episode_id = session.get("episodeId")
    if episode_id:
        if not FILE_ID.match(str(episode_id)):
            raise AbsError(tr("Audiobookshelf's episode is missing its id."))
        show = ((item.get("media") or {}).get("metadata") or {}).get("title")
        out.update({"podcast": True, "episode_id": str(episode_id), "show": show or ""})
    return out


def for_saving(abs_: AbsClient, item_id: str) -> dict:
    """A book's audio files for saving to a phone: the same files the
    player streams, with their sizes, so the phone can say how much room
    the book takes and play it with no connection."""
    item = abs_.get(f"/api/items/{item_id}", expanded=1) or {}
    if not FILE_ID.match(str(item.get("id") or "")):
        raise AbsError(tr("Audiobookshelf's book is missing its id."))
    media = item.get("media") or {}
    raw = list(media.get("tracks") or [])
    if any(t.get("startOffset") is None for t in raw):
        raw.sort(key=lambda t: int(t.get("index") or 0))
    else:
        raw.sort(key=lambda t: float(t.get("startOffset") or 0))
    tracks, offset = [], 0.0
    for t in raw:
        ino = _file_id(t)
        if ino is None:
            raise AbsError(tr("Audiobookshelf sent an audio file Bookend can't name."))
        duration = float(t.get("duration") or 0)
        start = t.get("startOffset")
        size = (t.get("metadata") or {}).get("size")
        tracks.append(
            {
                "index": len(tracks) + 1,
                "file_id": ino,
                "start_offset": float(start) if start is not None else offset,
                "duration": duration,
                "mime_type": t.get("mimeType") or "audio/mpeg",
                "size": int(size) if isinstance(size, (int, float)) else None,
                "url": f"/api/items/{item['id']}/audio/{ino}",
            }
        )
        offset = tracks[-1]["start_offset"] + duration
    if not tracks:
        raise AbsError(tr("This book has no audio to save."), 409)
    about = card(item, {})
    duration = float(media.get("duration") or 0) or offset
    chapters = _chapters(
        {"chapters": media.get("chapters"), "displayTitle": about["title"]}, tracks, duration
    )
    sizes = [t["size"] for t in tracks]
    return {
        "item_id": item["id"],
        "title": about["title"],
        "author": about["author"],
        "cover": about["cover"],
        "duration": duration,
        "size": sum(sizes) if None not in sizes else None,
        "tracks": tracks,
        "chapters": chapters,
    }


def start(
    abs_: AbsClient,
    item_id: str,
    *,
    device: dict,
    mime_types: list[str],
    can_play_hls: bool,
    user_agent: str | None = None,
    episode_id: str | None = None,
) -> dict:
    """Open a listening session (for a podcast episode, with ``episode_id``).
    ABS plays the files as they are when the device can play them all;
    otherwise it converts them as they play, but only for devices that can
    play a converted (HLS) stream."""
    body = {
        "deviceInfo": device,
        "supportedMimeTypes": mime_types,
        "mediaPlayer": "bookend",
        "forceDirectPlay": not can_play_hls,
        "forceTranscode": False,
    }
    headers = {"User-Agent": user_agent} if user_agent else None
    try:
        path = f"/api/items/{item_id}/play" + (f"/{episode_id}" if episode_id else "")
        session = abs_.post(path, body, headers=headers)
    except AbsError as e:
        if e.status == 404:  # ABS says 404 for a book without audio (or a missing episode)
            raise NothingToPlay() from None
        raise
    if not isinstance(session, dict):
        raise AbsError(tr("Audiobookshelf didn't start a listening session."))
    return session_out(session)


def _place_body(current_time: float, time_listened: float, duration: float) -> dict[str, Any]:
    return {"currentTime": current_time, "timeListened": time_listened, "duration": duration}


def save_place(
    abs_: AbsClient, item_id: str, current_time: float, duration: float, episode_id: str | None = None
) -> None:
    """Save the place straight to the person's progress (no session)."""
    body: dict[str, Any] = {"currentTime": current_time}
    if duration > 0:
        body["duration"] = duration
        body["progress"] = min(1.0, current_time / duration)
    abs_.patch(progress_path(item_id, episode_id), body)


def save_offline_place(
    abs_: AbsClient,
    item_id: str,
    current_time: float,
    duration: float,
    listened_at: int,
    episode_id: str | None = None,
) -> dict:
    """A place reached on a phone with no connection, sent once it's back.
    Kept only when nothing newer happened on another device meanwhile."""
    now = place(abs_, item_id, episode_id)
    if now and (now["last_update"] or 0) > listened_at:
        return {"saved": False, "progress": now}
    save_place(abs_, item_id, current_time, duration, episode_id)
    return {"saved": True, "progress": None}


def save(
    abs_: AbsClient,
    session_id: str,
    item_id: str,
    current_time: float,
    time_listened: float,
    duration: float,
    episode_id: str | None = None,
) -> bool:
    """Save the place in the session. Returns False when ABS no longer has
    the session (it restarted, or closed it); the place is saved anyway."""
    try:
        abs_.post(f"/api/session/{session_id}/sync", _place_body(current_time, time_listened, duration))
        return True
    except AbsError as e:
        if e.status != 404:
            raise
    save_place(abs_, item_id, current_time, duration, episode_id)
    return False


def close(
    abs_: AbsClient,
    session_id: str,
    item_id: str,
    current_time: float,
    time_listened: float,
    duration: float,
    episode_id: str | None = None,
) -> None:
    try:
        abs_.post(f"/api/session/{session_id}/close", _place_body(current_time, time_listened, duration))
    except AbsError as e:
        if e.status != 404:
            raise
        save_place(abs_, item_id, current_time, duration, episode_id)


def place(abs_: AbsClient, item_id: str, episode_id: str | None = None) -> dict | None:
    """The person's progress in this book (or episode), as ABS has it now."""
    try:
        return progress_out(abs_.get(progress_path(item_id, episode_id)))
    except AbsError as e:
        if e.status == 404:
            return None
        raise
