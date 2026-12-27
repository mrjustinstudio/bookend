import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import App from './App.jsx';
import Player from './pages/Player.jsx';
import PlayerBar from './player/PlayerBar.jsx';
import { PlayerProvider } from './player/PlayerContext.jsx';
import { formatSpeed } from './player/controls.jsx';
import { armada, makeEngine } from './player/testing.js';

function renderPlayer(engine, path = '/player') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <PlayerProvider engine={engine}>
        <Routes>
          <Route path="/player" element={<Player />} />
          <Route path="*" element={<p>Somewhere else</p>} />
        </Routes>
        <PlayerBar />
      </PlayerProvider>
    </MemoryRouter>,
  );
}

// Armada, playing 90 s into its second chapter ("Two", 60 s to 160 s).
async function playing() {
  const made = makeEngine();
  await made.engine.start('item-armada');
  made.audio.emit('loadedmetadata');
  return made;
}

describe('the player page', () => {
  it('shows the book, the chapter and the time left', async () => {
    const { engine } = await playing();
    renderPlayer(engine);
    expect(screen.getByRole('heading', { name: 'Armada' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Ernest Cline' })).toHaveAttribute('href', '/book/item-armada');
    expect(screen.getByText(/· 2 of 3/)).toBeInTheDocument();
    expect(screen.getByText('1:30')).toBeInTheDocument();
    expect(screen.getByText('−0:10')).toBeInTheDocument();
    expect(screen.getByText('2 min left in the book')).toBeInTheDocument();
    expect(screen.getByRole('slider', { name: 'Place in this chapter' })).toHaveValue('90');
  });

  it('plays, pauses, skips and changes chapter', async () => {
    const { engine } = await playing();
    renderPlayer(engine);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Skip forward 30 seconds' }));
    expect(engine.currentTime()).toBe(180);
    await user.click(screen.getByRole('button', { name: 'Rewind 10 seconds' }));
    expect(engine.currentTime()).toBe(170);
    await user.click(screen.getByRole('button', { name: 'Pause' }));
    expect(engine.getState().playing).toBe(false);
    expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Previous chapter' }));
    expect(engine.currentTime()).toBe(160);
    expect(screen.getByRole('button', { name: 'Next chapter' })).toBeDisabled(); // the last chapter
  });

  it('skips forward with a double tap on the right of the cover', async () => {
    const { engine } = await playing();
    renderPlayer(engine);
    const cover = screen.getByTestId('tap-cover');
    vi.spyOn(cover, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 200, height: 200 });
    fireEvent.click(cover, { clientX: 150 });
    expect(engine.currentTime()).toBe(150); // one tap does nothing
    fireEvent.click(cover, { clientX: 150 });
    expect(engine.currentTime()).toBe(180);
    expect(screen.getByText('+30 s')).toBeInTheDocument();
  });

  it('rewinds with a double tap on the left of the cover', async () => {
    const { engine } = await playing();
    renderPlayer(engine);
    const cover = screen.getByTestId('tap-cover');
    vi.spyOn(cover, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 200, height: 200 });
    fireEvent.click(cover, { clientX: 20 });
    fireEvent.click(cover, { clientX: 150 }); // the other side: not a double tap
    expect(engine.currentTime()).toBe(150);
    fireEvent.click(cover, { clientX: 20 });
    fireEvent.click(cover, { clientX: 20 });
    expect(engine.currentTime()).toBe(140);
    expect(screen.getByText('−10 s')).toBeInTheDocument();
  });

  it('changes speed and sets the sleep timer', async () => {
    const { engine } = await playing();
    renderPlayer(engine);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Faster' }));
    expect(screen.getByLabelText('Speed')).toHaveTextContent('1.1×');
    await user.click(screen.getByRole('button', { name: 'Sleep timer' }));
    await user.click(screen.getByRole('menuitem', { name: '15 min' }));
    const timer = screen.getByRole('button', { name: /Sleep timer: 15:00 left/ });
    await user.click(timer);
    expect(engine.sleepRemaining()).toBe(20 * 60);
    await user.click(screen.getByRole('button', { name: 'Turn off the sleep timer' }));
    expect(engine.getState().sleep).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Sleep timer' }));
    await user.click(screen.getByRole('menuitem', { name: 'End of chapter' }));
    expect(engine.getState().sleep).toEqual({ mode: 'chapter', end: 160 });
  });

  it('jumps to a chapter from the list', async () => {
    const { engine } = await playing();
    renderPlayer(engine);
    const current = screen.getByRole('button', { name: /^Two/, hidden: true });
    expect(current).toHaveAttribute('aria-current', 'true');
    await userEvent.setup().click(screen.getByRole('button', { name: /^One/, hidden: true }));
    expect(engine.currentTime()).toBe(0);
  });

  it('shows notes until you dismiss them', async () => {
    const { engine } = await playing();
    renderPlayer(engine);
    act(() => engine.set({ note: 'Picked up at 4:10, where you stopped on another device.' }));
    expect(screen.getByRole('status')).toHaveTextContent('Picked up at 4:10');
    await userEvent.setup().click(screen.getByRole('button', { name: 'OK' }));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('says when nothing is playing', () => {
    const { engine } = makeEngine();
    renderPlayer(engine);
    expect(screen.getByText('Nothing is playing.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Pick an audiobook' })).toHaveAttribute('href', '/library');
  });

  it('writes speeds the usual way', () => {
    expect(formatSpeed(1)).toBe('1.0×');
    expect(formatSpeed(1.1)).toBe('1.1×');
    expect(formatSpeed(1.25)).toBe('1.25×');
  });
});

describe('the player bar', () => {
  it('stays at the bottom of other pages while a book is loaded', async () => {
    const { engine } = await playing();
    renderPlayer(engine, '/library');
    const bar = screen.getByRole('region', { name: 'Player' });
    expect(within(bar).getByText('Armada')).toBeInTheDocument();
    expect(within(bar).getByText('Two')).toBeInTheDocument();
    expect(within(bar).getByRole('link', { name: 'Open the player: Armada' })).toHaveAttribute('href', '/player');
    await userEvent.setup().click(within(bar).getByRole('button', { name: 'Pause' }));
    expect(engine.getState().playing).toBe(false);
  });

  it('hides on the player page and when nothing is loaded', async () => {
    const { engine } = await playing();
    renderPlayer(engine);
    expect(screen.queryByRole('region', { name: 'Player' })).not.toBeInTheDocument();
    const idle = makeEngine().engine;
    renderPlayer(idle, '/library');
    expect(screen.queryByRole('region', { name: 'Player' })).not.toBeInTheDocument();
  });
});

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const handler = routes[`${init.method || 'GET'} ${url}`];
    if (!handler) return reply(404, { detail: 'Not here.' });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

describe('the book page', () => {
  const me = { id: 1, username: 'Robin', type: 'root', is_admin: true, can_download: true };
  const book = (over = {}) => ({
    id: 'item-phm',
    library_id: 'lib-audio',
    title: 'Project Hail Mary',
    subtitle: null,
    author: 'Andy Weir',
    authors: [{ id: 'author-weir', name: 'Andy Weir' }],
    narrators: [],
    series_list: [],
    chapters: [],
    description: null,
    published_year: null,
    duration: 3600,
    has_audio: true,
    ebook: null,
    cover: null,
    progress: { fraction: 0.25, current_time: 900, ebook_fraction: 0, finished: false, last_update: 1 },
    ...over,
  });

  it('plays an audiobook from where you stopped', async () => {
    const session = armada({
      item_id: 'item-phm',
      title: 'Project Hail Mary',
      author: 'Andy Weir',
      cover: null,
    });
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: me },
      'GET /api/libraries': [],
      'GET /api/items/item-phm': book(),
      'POST /api/items/item-phm/play': session,
    });
    render(
      <MemoryRouter initialEntries={['/book/item-phm']}>
        <App />
      </MemoryRouter>,
    );
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Resume' }));
    expect(await screen.findByText(/· 2 of 3/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Project Hail Mary' })).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u, i]) => u === '/api/items/item-phm/play' && i.method === 'POST');
    const sent = JSON.parse(call[1].body);
    expect(Array.isArray(sent.mime_types)).toBe(true);
    expect(typeof sent.can_play_hls).toBe('boolean');
  });

  it('offers Play for a book not started, and nothing to play for an ebook', async () => {
    mockFetch({
      'GET /api/auth/status': { user: me },
      'GET /api/libraries': [],
      'GET /api/items/item-phm': book({ progress: null }),
      'GET /api/items/item-rama': book({ id: 'item-rama', title: 'Rama', has_audio: false, progress: null }),
    });
    const { unmount } = render(
      <MemoryRouter initialEntries={['/book/item-phm']}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByRole('button', { name: 'Play' })).toBeInTheDocument();
    unmount();
    render(
      <MemoryRouter initialEntries={['/book/item-rama']}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Rama' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Play' })).not.toBeInTheDocument();
  });
});
