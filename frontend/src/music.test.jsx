import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { sectionsFor } from './App.jsx';
import Music, { MusicAlbum } from './pages/Music.jsx';
import Player from './pages/Player.jsx';
import { musicSession } from './player/engine.js';
import { PlayerProvider } from './player/PlayerContext.jsx';
import { makeEngine } from './player/testing.js';

const song = (id, title, duration, over = {}) => ({
  id,
  title,
  artist: 'The Quiet Owls',
  album: 'Night Garden',
  album_id: 'al-1',
  track: Number(id.slice(2)),
  duration,
  cover: '/api/music/cover/al-1',
  explicit: '',
  content_type: 'audio/mpeg',
  url: `/api/music/stream/${id}`,
  ...over,
});
const SONGS = [song('s-1', 'Moth Lanterns', 200), song('s-2', 'Fern Hour', 600, { explicit: 'explicit' })];
const LIST = { key: 'album:al-1', title: 'Night Garden', author: 'The Quiet Owls', cover: '/api/music/cover/al-1', songs: SONGS };
const played = (server) => server.calls.filter((c) => c.path.startsWith('/music/played/')).map((c) => [c.path, c.body.submission]);

describe('music in the player', () => {
  it('makes a list of songs one timeline, each song a chapter', () => {
    const session = musicSession(LIST);
    expect(session).toMatchObject({ music: true, item_id: 'music:album:al-1', duration: 800, session_id: null });
    expect(session.tracks.map((t) => [t.start_offset, t.url])).toEqual([
      [0, '/api/music/stream/s-1'],
      [200, '/api/music/stream/s-2'],
    ]);
    expect(session.chapters.map((c) => [c.start, c.end, c.title])).toEqual([
      [0, 200, 'Moth Lanterns'],
      [200, 800, 'Fern Hour'],
    ]);
  });

  it('plays from the song picked, tells Navidrome, and keeps no place', async () => {
    const { engine, audio, server } = makeEngine();
    engine.startMusic(LIST, { index: 1 });
    expect(audio.src).toBe('/api/music/stream/s-2');
    expect(engine.getState().session.title).toBe('Night Garden');
    expect(played(server)).toEqual([['/music/played/s-2', false]]);
    audio.emit('loadedmetadata');
    // Heard after four minutes of a ten-minute song (half would be five).
    for (let i = 0; i < 239; i += 1) engine.tick();
    expect(played(server)).toHaveLength(1);
    engine.tick();
    expect(played(server)).toEqual([['/music/played/s-2', false], ['/music/played/s-2', true]]);
    for (let i = 0; i < 100; i += 1) engine.tick();
    expect(played(server)).toHaveLength(2);
    audio.emit('pause');
    await engine.closeSession();
    expect(server.calls.some((c) => /\/(save|close|speed)$/.test(c.path))).toBe(false);
  });

  it('moves on to the next song, and says when the list is done', () => {
    const { engine, audio, server } = makeEngine();
    engine.startMusic(LIST);
    audio.emit('loadedmetadata');
    for (let i = 0; i < 100; i += 1) engine.tick();
    expect(played(server)).toEqual([['/music/played/s-1', false], ['/music/played/s-1', true]]);
    audio.emit('ended');
    expect(audio.src).toBe('/api/music/stream/s-2');
    expect(played(server).at(-1)).toEqual(['/music/played/s-2', false]);
    audio.emit('ended');
    expect(engine.getState().note).toBe("That's the end of the list.");
  });

  it('picks another song in the same list without starting over', () => {
    const { engine, audio } = makeEngine();
    engine.startMusic(LIST);
    const first = engine.getState().session;
    engine.startMusic(LIST, { index: 1 });
    expect(engine.getState().session).toBe(first);
    expect(audio.src).toBe('/api/music/stream/s-2');
  });
});

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const handler = routes[`${init.method || 'GET'} ${url}`];
    if (!handler) return reply(404, { detail: 'Not here.' });
    return reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

function renderAt(path, engine) {
  return render(
    <PlayerProvider engine={engine}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/music" element={<Music />} />
          <Route path="/music/:tab" element={<Music />} />
          <Route path="/music/album/:id" element={<MusicAlbum />} />
          <Route path="/player" element={<Player />} />
        </Routes>
      </MemoryRouter>
    </PlayerProvider>,
  );
}

const ALBUM = {
  id: 'al-1',
  name: 'Night Garden',
  artist: 'The Quiet Owls',
  artist_id: 'ar-1',
  year: 2021,
  songs: 2,
  duration: 800,
  genre: 'Ambient',
  cover: '/api/music/cover/al-1',
  explicit: 'clean',
};

describe('the Music section', () => {
  it('is in the menu only for people who see music', () => {
    const links = (user) => sectionsFor(user)[0].links.map((l) => l.label);
    expect(links({ kinds: ['audiobooks', 'ebooks'] })).not.toContain('Music');
    expect(links({ kinds: ['audiobooks', 'music'] })).toContain('Music');
  });

  it('finds music as you type, once typing pauses', async () => {
    const fetchMock = mockFetch({
      'GET /api/music/albums?sort=newest&page=1&size=60': { items: [], page: 1, more: false },
      'GET /api/music/search?q=night': { artists: [], albums: [ALBUM], songs: [] },
    });
    const { engine } = makeEngine();
    renderAt('/music', engine);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Find music'), 'night');
    expect(await screen.findByRole('link', { name: 'Night Garden, The Quiet Owls' })).toBeInTheDocument();
    const searches = fetchMock.mock.calls.filter(([u]) => u.startsWith('/api/music/search'));
    expect(searches.map(([u]) => u)).toEqual(['/api/music/search?q=night']);
  });

  it('shows the newest albums, then artists and playlists', async () => {
    mockFetch({
      'GET /api/music/albums?sort=newest&page=1&size=60': { items: [ALBUM], page: 1, more: false },
      'GET /api/music/artists': [{ id: 'ar-1', name: 'The Quiet Owls', albums: 2, cover: '/api/music/cover/ar-1' }],
    });
    const { engine } = makeEngine();
    renderAt('/music', engine);
    expect(await screen.findByRole('link', { name: 'Night Garden, The Quiet Owls' })).toHaveAttribute('href', '/music/album/al-1');
    const user = userEvent.setup();
    await user.click(screen.getByRole('link', { name: 'Artists' }));
    expect(await screen.findByRole('link', { name: /The Quiet Owls/ })).toHaveAttribute('href', '/music/artist/ar-1');
  });

  it('plays an album from the top, or from the song pressed', async () => {
    mockFetch({ 'GET /api/music/albums/al-1': { ...ALBUM, song_list: SONGS } });
    const { engine, audio } = makeEngine();
    renderAt('/music/album/al-1', engine);
    expect(await screen.findByRole('heading', { name: 'Night Garden' })).toBeInTheDocument();
    expect(screen.getByText('2021 · Ambient · 2 songs · 13 min')).toBeInTheDocument();
    expect(screen.getAllByLabelText('Explicit')).toHaveLength(1);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Play Fern Hour' }));
    expect(audio.src).toBe('/api/music/stream/s-2');
    await user.click(screen.getByRole('button', { name: 'Play' }));
    expect(audio.src).toBe('/api/music/stream/s-1');
    // The player calls songs songs, and has no speed, bookmarks or pop-out for music.
    expect(await screen.findByRole('button', { name: 'Next song' })).toBeInTheDocument();
    expect(screen.getByText('Songs (2)')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Pop out/ })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'The Quiet Owls' })).toHaveAttribute('href', '/music/album/al-1');
  });
});
