"""Music from Navidrome, shaped for Bookend's pages, with each person's
limits kept (services/limits.py): music must be turned on for them, and an
album or song above their highest age rating is left out (Navidrome's
explicit and clean tags, or a rating set by hand on the Ratings page, which
is kept per album)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import Connection
from ..words import tr
from . import connections
from .limits import ABOVE_RATING, Limits
from .navidrome import Navidrome, NavidromeError
from .versions import TimedCache

# Lists that change only when Navidrome scans, kept a little while.
_lists = TimedCache(120.0, size=64)
# Which album each song is in, and its tag, for checking a song someone plays.
_songs = TimedCache(3600.0, size=20_000)

SORTS = {
    "newest": "newest",
    "name": "alphabeticalByName",
    "random": "random",
    "played": "recent",
    "often": "frequent",
}


class NotConnected(NavidromeError):
    def __init__(self):
        super().__init__(str(connections.NotConnected(connections.NAVIDROME)), 503)


def client(db: Session, transport: Any = None) -> Navidrome:
    row = db.get(Connection, connections.NAVIDROME)
    if row is None or not row.url:
        raise NotConnected()
    return Navidrome(row.url, row.username or "", row.key, transport)


def forget() -> None:
    _lists.drop()
    _songs.drop()


def cover(art_id: Any) -> str | None:
    return f"/api/music/cover/{art_id}" if art_id else None


def explicit_of(x: dict) -> str:
    value = x.get("explicitStatus")
    return value if value in ("explicit", "clean") else ""


def artist_out(a: dict) -> dict:
    return {
        "id": a.get("id"),
        "name": a.get("name") or "Unknown artist",
        "albums": a.get("albumCount") or 0,
        "cover": cover(a.get("coverArt") or (f"ar-{a['id']}" if a.get("id") else None)),
    }


def album_out(a: dict) -> dict:
    return {
        "id": a.get("id"),
        "name": a.get("name") or a.get("album") or "Untitled",
        "artist": a.get("artist") or a.get("displayArtist") or "",
        "artist_id": a.get("artistId"),
        "year": a.get("year"),
        "songs": a.get("songCount") or 0,
        "duration": float(a.get("duration") or 0),
        "genre": a.get("genre"),
        "cover": cover(a.get("coverArt") or a.get("id")),
        "explicit": explicit_of(a),
        "added_at": a.get("created"),
    }


def song_out(s: dict) -> dict:
    return {
        "id": s.get("id"),
        "title": s.get("title") or "Untitled",
        "artist": s.get("artist") or s.get("displayArtist") or "",
        "artist_id": s.get("artistId"),
        "album": s.get("album") or "",
        "album_id": s.get("albumId"),
        "track": s.get("track"),
        "disc": s.get("discNumber"),
        "year": s.get("year"),
        "duration": float(s.get("duration") or 0),
        "cover": cover(s.get("coverArt") or s.get("albumId")),
        "explicit": explicit_of(s),
        "content_type": s.get("contentType") or "audio/mpeg",
        "suffix": s.get("suffix"),
        "url": f"/api/music/stream/{s.get('id')}",
    }


def playlist_out(p: dict) -> dict:
    return {
        "id": p.get("id"),
        "name": p.get("name") or "Playlist",
        "songs": p.get("songCount") or 0,
        "duration": float(p.get("duration") or 0),
        "owner": p.get("owner"),
        "cover": cover(p.get("coverArt")),
        "comment": p.get("comment") or "",
    }


# --- limits ---------------------------------------------------------------------


def album_allowed(limits: Limits | None, album: dict) -> bool:
    if limits is None or not limits.rated:
        return True
    return limits.allows("music", str(album.get("id") or ""), {"navidrome": explicit_of(album)})


def song_allowed(limits: Limits | None, song: dict) -> bool:
    """A song's own tag, weighed with any rating its album was given by hand."""
    if limits is None or not limits.rated:
        return True
    return limits.allows("music", str(song.get("albumId") or ""), {"navidrome": explicit_of(song)})


def albums_kept(limits: Limits | None, albums: list[dict]) -> list[dict]:
    return [a for a in albums if album_allowed(limits, a)]


def songs_kept(limits: Limits | None, songs: list[dict]) -> list[dict]:
    return [s for s in songs if song_allowed(limits, s)]


def _kept(key: tuple, fn):
    found = _lists.get(key)
    if found is None:
        found = fn()
        _lists.put(key, found)
    return found


# --- pages ----------------------------------------------------------------------


def artists(nd: Navidrome, limits: Limits | None) -> list[dict]:
    found = _kept(("artists",), nd.artists)
    if limits is not None and limits.rated:
        # An artist shows when at least one of their albums may.
        albums = _kept(("all-albums",), lambda: list(nd.every_album()))
        shown = {a.get("artistId") for a in albums if album_allowed(limits, a)}
        found = [a for a in found if a.get("id") in shown]
    return [artist_out(a) for a in found]


def artist(nd: Navidrome, limits: Limits | None, artist_id: str) -> dict:
    a = _kept(("artist", artist_id), lambda: nd.artist(artist_id))
    albums = albums_kept(limits, a.get("album") or [])
    if not albums and (limits is not None and limits.rated):
        if albums_kept(limits.unrated(), a.get("album") or []):
            raise NavidromeError(tr(ABOVE_RATING), 403)
        raise NavidromeError(tr("Not found in Navidrome."), 404)
    return {**artist_out(a), "album_list": [album_out(x) for x in albums]}


def albums(nd: Navidrome, limits: Limits | None, sort: str, page: int, size: int) -> dict:
    kind = SORTS[sort]
    if limits is None or not limits.rated:
        found = nd.albums(kind, size + 1, (page - 1) * size)
        return {"items": [album_out(a) for a in found[:size]], "page": page, "more": len(found) > size}
    # Limited: read a few pages ahead and keep what they may see.
    out: list[dict] = []
    offset = 0
    skip = (page - 1) * size
    while len(out) < skip + size + 1:
        chunk = nd.albums(kind, 500, offset)
        out += albums_kept(limits, chunk)
        if len(chunk) < 500 or kind == "random":
            break
        offset += 500
    return {
        "items": [album_out(a) for a in out[skip : skip + size]],
        "page": page,
        "more": len(out) > skip + size,
    }


def album(nd: Navidrome, limits: Limits | None, album_id: str) -> dict:
    a = nd.album(album_id)
    if not album_allowed(limits, a):
        raise NavidromeError(tr(ABOVE_RATING), 403)
    songs = songs_kept(limits, a.get("song") or [])
    for s in songs:
        _songs.put(str(s.get("id")), (str(s.get("albumId") or album_id), explicit_of(s)))
    return {**album_out(a), "song_list": [song_out(s) for s in songs]}


def playlists(nd: Navidrome) -> list[dict]:
    return [playlist_out(p) for p in nd.playlists()]


def playlist(nd: Navidrome, limits: Limits | None, playlist_id: str) -> dict:
    p = nd.playlist(playlist_id)
    songs = songs_kept(limits, p.get("entry") or [])
    for s in songs:
        _songs.put(str(s.get("id")), (str(s.get("albumId") or ""), explicit_of(s)))
    return {**playlist_out(p), "song_list": [song_out(s) for s in songs]}


def search(nd: Navidrome, limits: Limits | None, query: str) -> dict:
    found = nd.search(query)
    albums_ = albums_kept(limits, found.get("album") or [])
    songs = songs_kept(limits, found.get("song") or [])
    artists_ = found.get("artist") or []
    if limits is not None and limits.rated:
        shown = {a.get("artistId") for a in albums_} | {s.get("artistId") for s in songs}
        artists_ = [a for a in artists_ if a.get("id") in shown]
    return {
        "artists": [artist_out(a) for a in artists_],
        "albums": [album_out(a) for a in albums_],
        "songs": [song_out(s) for s in songs],
    }


def may_play(nd: Navidrome, limits: Limits | None, song_id: str) -> None:
    """Stop here (404) unless they may hear this song."""
    if limits is None or not limits.rated:
        return
    kept = _songs.get(song_id)
    if kept is None:
        s = nd.song(song_id)
        kept = (str(s.get("albumId") or ""), explicit_of(s))
        _songs.put(song_id, kept)
    album_id, tag = kept
    if not limits.allows("music", album_id, {"navidrome": tag}):
        raise NavidromeError(tr(ABOVE_RATING), 403)


def every_album(nd: Navidrome) -> list[dict]:
    """Every album, for the Ratings page (kept a little while)."""
    return _kept(("all-albums",), lambda: list(nd.every_album()))
