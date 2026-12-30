import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { sectionsFor } from './App.jsx';
import Podcasts, { episodeLine, PodcastShow } from './pages/Podcasts.jsx';
import Player from './pages/Player.jsx';
import { playPath } from './player/engine.js';
import { PlayerProvider } from './player/PlayerContext.jsx';
import { makeEngine } from './player/testing.js';

const DAY = 86_400_000;
const NOW = Date.UTC(2026, 11, 29, 12);
const episode = (id, title, over = {}) => ({
  id,
  show_id: 'pod-1',
  show: 'Science Hour',
  author: 'Sam Lee',
  cover: '/api/items/pod-1/cover?v=1',
  title,
  summary: `All about ${title}.`,
  season: '1',
  episode: id.slice(-1),
  type: 'full',
  published_at: NOW - 3 * DAY,
  duration: 1200,
  progress: null,
  new: false,
  ...over,
});
const COMETS = episode('ep-2', 'Comets', { new: true });
const STARS = episode('ep-1', 'Stars', { published_at: NOW - 60 * DAY, duration: 1800 });
const SHOW = {
  id: 'pod-1',
  library_id: 'lib-pod',
  title: 'Science Hour',
  author: 'Sam Lee',
  cover: '/api/items/pod-1/cover?v=1',
  explicit: false,
  genres: ['Science'],
  episodes: 2,
  new: 1,
  added_at: 1,
};
const LATE = { ...SHOW, id: 'pod-2', title: 'Late Night Talk', author: 'Pat Jones', explicit: true, new: 0 };
const PAGE = {
  libraries: [{ id: 'lib-pod', name: 'Podcasts' }],
  continue: [episode('ep-1', 'Stars', { progress: { fraction: 0.5, current_time: 900, finished: false, last_update: 5 } })],
  latest: [COMETS, STARS],
  shows: [LATE, SHOW],
};
const SESSION = {
  session_id: 'play-9',
  item_id: 'pod-1',
  episode_id: 'ep-2',
  podcast: true,
  show: 'Science Hour',
  title: 'Comets',
  author: 'Sam Lee',
  cover: '/api/items/pod-1/cover?v=1',
  duration: 1200,
  start_time: 0,
  converted: false,
  speed: 1.25,
  tracks: [{ index: 1, start_offset: 0, duration: 1200, mime_type: 'audio/mpeg', url: '/api/podcasts/shows/pod-1/audio/502' }],
  chapters: [{ start: 0, end: 1200, title: 'Comets' }],
};

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const handler = routes[`${init.method || 'GET'} ${url}`];
    if (!handler) return reply(404, { detail: 'Not here.' });
    return reply(200, typeof handler === 'function' ? handler(init) : handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

function renderAt(path, engine) {
  return render(
    <PlayerProvider engine={engine}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/podcasts" element={<Podcasts />} />
          <Route path="/podcasts/show/:id" element={<PodcastShow />} />
          <Route path="/player" element={<Player />} />
        </Routes>
      </MemoryRouter>
    </PlayerProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe('podcasts in the player', () => {
  it('starts an episode at its own address and keeps its place like a book', async () => {
    const { engine, audio, server } = makeEngine({
      replies: { 'POST /podcasts/shows/pod-1/episodes/ep-2/play': { ...SESSION, start_time: 300 } },
    });
    await engine.startEpisode('pod-1', 'ep-2');
    expect(audio.src).toBe('/api/podcasts/shows/pod-1/audio/502');
    expect(engine.getState()).toMatchObject({ time: 300, speed: 1.25 });
    // The same episode again just plays on; a book with the podcast's id is another thing.
    await engine.startEpisode('pod-1', 'ep-2');
    expect(server.calls.filter((c) => c.path.endsWith('/play'))).toHaveLength(1);
    audio.emit('loadedmetadata');
    await engine.save();
    expect(server.calls.at(-1)).toMatchObject({ path: '/play/play-9/save', method: 'POST' });
    audio.emit('ended');
    expect(engine.getState().note).toBe("That's the end of the episode.");
  });

  it('starts a forgotten episode session again at the episode', async () => {
    const { engine, server } = makeEngine({
      replies: {
        'POST /podcasts/shows/pod-1/episodes/ep-2/play': SESSION,
        'POST /play/play-9/save': { open: false },
      },
    });
    await engine.startEpisode('pod-1', 'ep-2');
    await engine.save();
    expect(server.calls.filter((c) => c.path === '/podcasts/shows/pod-1/episodes/ep-2/play')).toHaveLength(2);
    expect(playPath({ item_id: 'item-1' })).toBe('/items/item-1/play');
  });

  it('says how much is left, or that it was played', () => {
    expect(episodeLine({ ...STARS, published_at: Date.UTC(2026, 10, 2, 12) })).toBe('November 2, 2026 · 30 min');
    expect(episodeLine({ ...STARS, published_at: null, progress: { current_time: 900, finished: false } })).toBe('15 min left');
    expect(episodeLine({ ...STARS, published_at: null, progress: { current_time: 0, finished: true } })).toBe('Played');
  });
});

describe('the Podcasts section', () => {
  it('is in the menu only when there are podcasts for them', () => {
    const links = (user, has) => sectionsFor(user, 0, has)[0].links.map((l) => l.label);
    expect(links({ kinds: ['audiobooks', 'podcasts'] }, false)).not.toContain('Podcasts');
    expect(links({ kinds: ['audiobooks', 'podcasts'] }, true)).toContain('Podcasts');
  });

  it('lists episodes to carry on, the newest, and every show with its new ones', async () => {
    mockFetch({ 'GET /api/podcasts': PAGE });
    const { engine } = makeEngine();
    renderAt('/podcasts', engine);
    expect(await screen.findByRole('heading', { name: 'Podcasts' })).toBeInTheDocument();
    const going = screen.getByRole('region', { name: 'Continue listening' });
    expect(within(going).getByText('Stars')).toBeInTheDocument();
    expect(within(going).getByRole('button', { name: 'Carry on Stars' })).toBeInTheDocument();
    const latest = screen.getByRole('region', { name: 'Latest episodes' });
    expect(within(latest).getAllByText('New')).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Science Hour Sam Lee 1 new' })).toHaveAttribute('href', '/podcasts/show/pod-1');
    expect(screen.getByText('1 new', { selector: '[aria-hidden="true"]' })).toBeInTheDocument();
    expect(screen.getAllByTitle('Explicit')).toHaveLength(1);
    const user = userEvent.setup();
    await user.type(screen.getByRole('searchbox', { name: 'Find a podcast' }), 'late');
    expect(screen.queryByRole('link', { name: /Science Hour Sam Lee/ })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Late Night Talk Explicit Pat Jones' })).toBeInTheDocument();
  });

  it('says so when Audiobookshelf has no podcasts for them', async () => {
    mockFetch({ 'GET /api/podcasts': { libraries: [], continue: [], latest: [], shows: [] } });
    renderAt('/podcasts', makeEngine().engine);
    expect(await screen.findByText('Audiobookshelf has no podcast library for you yet.')).toBeInTheDocument();
  });

  it('plays an episode from its show, and the player leads back to the show', async () => {
    mockFetch({ 'GET /api/podcasts/shows/pod-1?sort=newest': { ...SHOW, description: 'The science show.', episode_list: [COMETS, STARS] } });
    const { engine, audio } = makeEngine({ replies: { 'POST /podcasts/shows/pod-1/episodes/ep-2/play': SESSION } });
    renderAt('/podcasts/show/pod-1', engine);
    expect(await screen.findByRole('heading', { name: 'Science Hour' })).toBeInTheDocument();
    expect(screen.getByText('2 episodes · 1 new · Science')).toBeInTheDocument();
    expect(screen.getByText('The science show.')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Play Comets' }));
    expect(audio.src).toBe('/api/podcasts/shows/pod-1/audio/502');
    expect(await screen.findByRole('button', { name: 'Pause Comets' })).toBeInTheDocument();
  });

  it('marks one episode, some, or all of them played', async () => {
    const asked = [];
    const fetch = mockFetch({
      'GET /api/podcasts/shows/pod-1?sort=newest': { ...SHOW, description: '', episode_list: [COMETS, STARS] },
      'POST /api/podcasts/shows/pod-1/finished': (init) => {
        asked.push(JSON.parse(init.body));
        return { changed: 1 };
      },
    });
    renderAt('/podcasts/show/pod-1', makeEngine().engine);
    await screen.findByRole('heading', { name: 'Science Hour' });
    const user = userEvent.setup();
    await user.click(screen.getAllByRole('button', { name: 'Mark played' })[0]);
    expect(asked.at(-1)).toEqual({ episode_ids: ['ep-2'], finished: true });
    await user.click(screen.getByRole('checkbox', { name: 'Choose Stars' }));
    await user.click(screen.getByRole('button', { name: 'Mark 1 played' }));
    expect(asked.at(-1)).toEqual({ episode_ids: ['ep-1'], finished: true });
    await user.click(await screen.findByRole('button', { name: 'Mark all played' }));
    expect(asked.at(-1)).toEqual({ episode_ids: ['ep-2', 'ep-1'], finished: true });
    // Each change reads the show again.
    expect(fetch.mock.calls.filter(([url]) => url === '/api/podcasts/shows/pod-1?sort=newest').length).toBeGreaterThanOrEqual(3);
  });
});

describe('the player page for an episode', () => {
  it('leads to the podcast, counts down the episode, and has speed but no bookmarks or pop-out', async () => {
    mockFetch({});
    const { engine } = makeEngine({ replies: { 'POST /podcasts/shows/pod-1/episodes/ep-2/play': SESSION } });
    await engine.startEpisode('pod-1', 'ep-2');
    renderAt('/player', engine);
    expect(await screen.findByRole('link', { name: 'Sam Lee' })).toHaveAttribute('href', '/podcasts/show/pod-1');
    expect(screen.getAllByText(/left in the episode/).length).toBeGreaterThan(0);
    expect(screen.queryByRole('button', { name: /Pop out/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Bookmarks/)).not.toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Faster' }).length).toBeGreaterThan(0);
  });
});
