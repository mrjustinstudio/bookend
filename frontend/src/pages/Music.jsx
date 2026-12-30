import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { PillTab, PillTabs } from '../components/PillTabs.jsx';
import { api } from '../api.js';
import { Cover } from '../components/BookCard.jsx';
import SearchArea, { NothingFound, Placeholders, SearchButton, useSearching, useTypeToSearch } from '../components/Searching.jsx';
import { formatClock, formatDuration } from '../format.js';
import { usePlayer } from '../player/PlayerContext.jsx';
import { Loading, Problem } from '../components/States.jsx';
import { N, t, tp } from '../i18n.js';

// Music, from Navidrome: albums, artists and playlists, played in Bookend's
// own player (an album or a playlist is one list, each song a chapter).

// Each label shown with t().
export const ALBUM_ORDERS = [
  { value: 'newest', label: N('Recently added') },
  { value: 'name', label: N('Name') },
  { value: 'played', label: N('Recently played') },
  { value: 'often', label: N('Most played') },
  { value: 'random', label: N('Random') },
];
const PAGE_SIZE = 60;

// An album's or playlist's "12 songs" ("1 songs" in English, as before).
const songCount = (n) => tp(n, '{n} song', '{n} songs');


export function Explicit({ value }) {
  if (value !== 'explicit') return null;
  return (
    <>
      <span title={t('Explicit')} aria-hidden="true"
        className="ml-1 inline-flex h-4 min-w-4 items-center justify-center rounded-sm bg-zinc-700 px-1 align-middle text-[10px] font-semibold text-zinc-100">
        E
      </span>
      <span className="sr-only"> {t('Explicit')}</span>
    </>
  );
}

export function AlbumCard({ album }) {
  return (
    <Link to={`/music/album/${album.id}`} className="group block space-y-1">
      <Cover src={album.cover} title={album.name} width={400} />
      <p className="line-clamp-2 text-sm font-medium group-hover:text-sky-400">
        {album.name}<Explicit value={album.explicit} />
      </p>
      <p className="line-clamp-1 text-xs text-zinc-400">{album.artist}{album.year ? ` · ${album.year}` : ''}</p>
    </Link>
  );
}

function AlbumGrid({ items }) {
  return (
    <div className="cover-grid">
      {items.map((a) => <AlbumCard key={a.id} album={a} />)}
    </div>
  );
}

function ArtistList({ items }) {
  return (
    <ul className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((a) => (
        <li key={a.id}>
          <Link to={`/music/artist/${a.id}`} className="flex min-h-11 items-center gap-3 rounded-md px-2 py-1 hover:bg-zinc-800">
            <div className="w-10 shrink-0"><Cover src={a.cover} title="" width={120} className="rounded-full" /></div>
            <span className="min-w-0 flex-1 truncate">{a.name}</span>
            <span className="text-xs text-zinc-500">{tp(a.albums, '{n} album', '{n} albums')}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

// Songs to play: pressing one plays the list from there.
export function SongList({ songs, list, showAlbum = false }) {
  const [state, player] = usePlayer();
  const playing = state.session && state.session.item_id === `music:${list.key}` ? state.session : null;
  const current = playing ? playing.chapters.findIndex((c) => state.time >= c.start && state.time < c.end) : -1;
  return (
    <ol className="divide-y divide-zinc-800 rounded-md border border-zinc-800">
      {songs.map((s, i) => (
        <li key={`${s.id}-${i}`}>
          <button type="button" onClick={() => player.startMusic({ ...list, songs }, { index: i })}
            aria-current={i === current ? 'true' : undefined}
            className={`flex min-h-11 w-full items-center gap-3 px-3 py-1.5 text-left hover:bg-zinc-800 ${i === current ? 'text-sky-400' : ''}`}>
            {/* Named "Play" and the words it shows; the list already says each song's place in it.
                The {' '} keep the words apart in that name and take no room on the screen. */}
            <span className="w-6 shrink-0 text-right text-xs text-zinc-500" aria-hidden="true">{showAlbum ? i + 1 : s.track || i + 1}</span>
            <span className="sr-only">{t('Play')} </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate">{s.title}<Explicit value={s.explicit} /></span>{' '}
              <span className="block truncate text-xs text-zinc-400">
                {showAlbum ? `${s.artist}${s.album ? ` · ${s.album}` : ''}` : s.artist}
              </span>
            </span>{' '}
            <span className="shrink-0 text-xs text-zinc-500">{formatClock(s.duration)}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}

function PlayButtons({ list, songs }) {
  const [, player] = usePlayer();
  const navigate = useNavigate();
  if (!songs.length) return null;
  const play = (from) => {
    player.startMusic({ ...list, songs }, { index: from });
    navigate('/player');
  };
  return (
    <div className="flex flex-wrap gap-2">
      <button type="button" className="btn" onClick={() => play(0)}>{t('Play')}</button>
      <button type="button" className="btn-quiet" onClick={() => play(Math.floor(Math.random() * songs.length))}>
        {t('Play from a random song')}
      </button>
    </div>
  );
}

// What `path` answered; nothing (null) while it's on its way, even when the
// page moves from one album to another.
function useLoad(path) {
  const [got, setGot] = useState({ path: null, data: null, error: null });
  useEffect(() => {
    let live = true;
    api(path)
      .then((data) => live && setGot({ path, data, error: null }))
      .catch((e) => live && setGot({ path, data: null, error: e }));
    return () => {
      live = false;
    };
  }, [path]);
  return got.path === path ? [got.data, got.error] : [null, null];
}

function Albums() {
  const [order, setOrder] = useState('newest');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const path = (page) => `/music/albums?sort=${order}&page=${page}&size=${PAGE_SIZE}`;

  useEffect(() => {
    let live = true;
    api(`/music/albums?sort=${order}&page=1&size=${PAGE_SIZE}`)
      .then((r) => {
        if (!live) return;
        setData(r);
        setError(null);
      })
      .catch((e) => live && setError(e));
    return () => {
      live = false;
    };
  }, [order]);

  const more = async () => {
    setBusy(true);
    try {
      const r = await api(path(data.page + 1));
      setData((old) => ({ ...r, items: [...old.items, ...r.items] }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const choose = (value) => {
    setData(null);
    setOrder(value);
  };

  return (
    <div className="space-y-4">
      <select className="field w-auto" aria-label={t('Sort by')} value={order} onChange={(e) => choose(e.target.value)}>
        {ALBUM_ORDERS.map((o) => <option key={o.value} value={o.value}>{t(o.label)}</option>)}
      </select>
      <Problem error={error} />
      {!data && !error && <Placeholders shape="books" />}
      {data && data.items.length === 0 && <p className="text-sm text-zinc-400">{t('No albums here yet.')}</p>}
      {data && <AlbumGrid items={data.items} />}
      {data && data.more && (
        <button type="button" className="btn-quiet" disabled={busy} onClick={more}>{t('Show more')}</button>
      )}
    </div>
  );
}

function Artists() {
  const [data, error] = useLoad('/music/artists');
  if (error) return <Problem error={error} />;
  if (!data) return <Placeholders shape="lines" />;
  if (!data.length) return <p className="text-sm text-zinc-400">{t('No artists here yet.')}</p>;
  return <ArtistList items={data} />;
}

function Playlists() {
  const [data, error] = useLoad('/music/playlists');
  if (error) return <Problem error={error} />;
  if (!data) return <Placeholders shape="lines" />;
  if (!data.length) {
    return <p className="text-sm text-zinc-400">{t('No playlists yet. Playlists made in Navidrome show here.')}</p>;
  }
  return (
    <ul className="divide-y divide-zinc-800 rounded-md border border-zinc-800">
      {data.map((p) => (
        <li key={p.id}>
          <Link to={`/music/playlist/${p.id}`} className="flex min-h-11 items-center justify-between gap-3 px-3 py-2 hover:bg-zinc-800">
            <span className="min-w-0 truncate">{p.name}</span>
            <span className="shrink-0 text-xs text-zinc-500">{tp(p.songs, '{n} song', '{n} songs')}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function MusicSearch() {
  const [q, setQ] = useState('');
  const [found, setFound] = useState(null);
  const [error, setError] = useState(null);
  const search = useSearching();
  const { run, stop } = search;

  // Searches as you type; Find or Enter searches at once.
  const typing = useTypeToSearch((words, { least }) => {
    setFound(null);
    setError(null);
    run({ words, least }, () => api(`/music/search?q=${encodeURIComponent(words)}`), setFound, setError);
  }, () => {
    stop();
    setFound(null);
    setError(null);
  });

  const submit = (e) => {
    e.preventDefault();
    typing.now(q);
  };

  const nothing = found && !found.artists.length && !found.albums.length && !found.songs.length;
  return (
    <div className="space-y-3">
      <form role="search" className="flex gap-2" onSubmit={submit}>
        <input className="field" type="search" placeholder={t('Find music')} aria-label={t('Find music')} value={q}
          onChange={(e) => {
            setQ(e.target.value);
            typing.typed(e.target.value);
          }} />
        <SearchButton searching={search.searching} className="btn-quiet">{t('Find')}</SearchButton>
      </form>
      <SearchArea search={search} shape="books" count={6}>
        <Problem error={error} />
        {nothing && <NothingFound words={search.words} />}
        {found && found.artists.length > 0 && (
          <section className="space-y-2"><h2 className="font-medium">{t('Artists')}</h2><ArtistList items={found.artists} /></section>
        )}
        {found && found.albums.length > 0 && (
          <section className="space-y-2"><h2 className="font-medium">{t('Albums')}</h2><AlbumGrid items={found.albums} /></section>
        )}
        {found && found.songs.length > 0 && (
          <section className="space-y-2">
            <h2 className="font-medium">{t('Songs')}</h2>
            <SongList songs={found.songs} list={{ key: `search:${search.words}`, title: t('Songs for “{words}”', { words: search.words }) }} showAlbum />
          </section>
        )}
      </SearchArea>
    </div>
  );
}

const TABS = { albums: Albums, artists: Artists, playlists: Playlists };

export default function Music() {
  const { tab = 'albums' } = useParams();
  const Shelf = TABS[tab] || Albums;
  return (
    <div className="space-y-4">
      <h1 className="sr-only">{t('Music')}</h1>
      <MusicSearch />
      <PillTabs label={t('Music')}>
        <PillTab to="/music" end>{t('Albums')}</PillTab>
        <PillTab to="/music/artists">{t('Artists')}</PillTab>
        <PillTab to="/music/playlists">{t('Playlists')}</PillTab>
      </PillTabs>
      <Shelf key={tab} />
    </div>
  );
}

export function MusicAlbum() {
  const { id } = useParams();
  const [album, error] = useLoad(`/music/albums/${id}`);
  if (error) return <Problem error={error} />;
  if (!album) return <Loading shape="title" />;
  const list = { key: `album:${album.id}`, title: album.name, author: album.artist, cover: album.cover };
  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="w-48 shrink-0"><Cover src={album.cover} title={album.name} width={600} /></div>
        <div className="space-y-2">
          <h1 className="text-2xl font-semibold" data-title={album.name}>{album.name}<Explicit value={album.explicit} /></h1>
          {album.artist_id
            ? <Link className="text-sky-400 hover:underline" to={`/music/artist/${album.artist_id}`}>{album.artist}</Link>
            : <p>{album.artist}</p>}
          <p className="text-sm text-zinc-400">
            {[album.year, album.genre, songCount(album.song_list.length), formatDuration(album.duration)].filter(Boolean).join(' · ')}
          </p>
          <PlayButtons list={list} songs={album.song_list} />
        </div>
      </div>
      {album.song_list.length === 0
        ? <p className="text-sm text-zinc-400">{t('No songs here you can play.')}</p>
        : <SongList songs={album.song_list} list={list} />}
    </div>
  );
}

export function MusicArtist() {
  const { id } = useParams();
  const [artist, error] = useLoad(`/music/artists/${id}`);
  if (error) return <Problem error={error} />;
  if (!artist) return <Loading shape="title" />;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">{artist.name}</h1>
      <AlbumGrid items={artist.album_list} />
    </div>
  );
}

export function MusicPlaylist() {
  const { id } = useParams();
  const [playlist, error] = useLoad(`/music/playlists/${id}`);
  if (error) return <Problem error={error} />;
  if (!playlist) return <Loading shape="title" />;
  const list = { key: `playlist:${playlist.id}`, title: playlist.name, author: t('Playlist'), cover: playlist.song_list[0]?.cover || null };
  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold">{playlist.name}</h1>
        <p className="text-sm text-zinc-400">
          {songCount(playlist.song_list.length)}{playlist.comment ? ` · ${playlist.comment}` : ''}
        </p>
        <PlayButtons list={list} songs={playlist.song_list} />
      </div>
      {playlist.song_list.length === 0
        ? <p className="text-sm text-zinc-400">{t('No songs here you can play.')}</p>
        : <SongList songs={playlist.song_list} list={list} />}
    </div>
  );
}
