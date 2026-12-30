import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import ComicReader from './pages/ComicReader.jsx';
import { ReadingSettings } from './pages/Settings.jsx';
import AccountMenu from './components/AccountMenu.jsx';
import { PlayerProvider } from './player/PlayerContext.jsx';
import { makeEngine } from './player/testing.js';
import { THEMES, bookStyles, tintLayers } from './reader/foliate.js';
import { DEVICE_KEY, READER_DEFAULTS, pickLooks, readDeviceLooks } from './reader/settings.js';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

afterEach(() => window.localStorage.clear());

describe('reading themes, warmth and dim', () => {
  it('has the six themes, dark ones telling the browser so', () => {
    expect(Object.keys(THEMES)).toEqual(['light', 'sepia', 'dark', 'black', 'eink', 'night']);
    expect(THEMES.black.bg).toBe('#000000');
    expect(bookStyles({ ...READER_DEFAULTS, theme: 'black' })).toContain('color-scheme: dark');
    expect(bookStyles({ ...READER_DEFAULTS, theme: 'night' })).toContain(THEMES.night.fg);
    expect(bookStyles({ ...READER_DEFAULTS, theme: 'eink' })).toContain('color-scheme: light');
  });

  it('keeps E-Ink still and pure black on white', () => {
    const css = bookStyles({ ...READER_DEFAULTS, theme: 'eink' });
    expect(css).toContain('background: #ffffff');
    expect(css).toContain('color: #000000');
    expect(css).toContain('transition: none');
    expect(css).toContain('animation: none');
    expect(bookStyles({ ...READER_DEFAULTS, theme: 'sepia' })).not.toContain('transition: none');
  });

  it('turns warmth and dim into see-through layers', () => {
    expect(tintLayers({ warmth: 0, dim: 0 })).toEqual({ warmth: null, dim: null });
    const { warmth, dim } = tintLayers({ warmth: 60, dim: 30 });
    expect(warmth).toMatchObject({ mixBlendMode: 'multiply', opacity: 0.3 });
    expect(dim).toMatchObject({ background: '#000000', opacity: 0.3 });
    // Never darker than 80%, whatever arrives.
    expect(tintLayers({ dim: 100 }).dim.opacity).toBe(0.8);
  });

  it('keeps only looks the server would take', () => {
    expect(pickLooks({ theme: 'neon', text_size: 900, warmth: '40', dim: -5, font: 'serif' })).toEqual({
      text_size: 250, warmth: 40, dim: 0, font: 'serif',
    });
    expect(pickLooks({ line_spacing: 1.73, margins: 'huge', layout: 'scroll', comic_fit: 'width', comic_direction: 'up' })).toEqual({
      line_spacing: 1.75, layout: 'scroll', comic_fit: 'width',
    });
    expect(pickLooks({ line_spacing: 9 })).toEqual({ line_spacing: 2.5 });
    expect(pickLooks({ theme: 'night', warmth: null })).toEqual({ theme: 'night' });
    window.localStorage.setItem(DEVICE_KEY, 'not json');
    expect(readDeviceLooks()).toBeNull();
  });
});

const CHAPTER = {
  id: 1002, series_id: 7, series_name: 'A Series', title: '#2', pages: 3, manga: false,
  previous_id: null, next_id: null, place: null,
};

function comicServer(reader = READER_DEFAULTS) {
  const fn = vi.fn((url, init = {}) => {
    const method = init.method || 'GET';
    if (url === '/api/me/settings' && method === 'GET') return reply(200, { reader });
    if (url === '/api/me/settings' && method === 'PATCH') return reply(200, { reader: { ...reader, ...JSON.parse(init.body).reader } });
    if (url === '/api/comics/chapters/1002') return reply(200, CHAPTER);
    return reply(404, { detail: 'Not here.' });
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const patches = (fetchMock) =>
  fetchMock.mock.calls.filter(([, init]) => init && init.method === 'PATCH').map(([, init]) => JSON.parse(init.body));

function openComic() {
  return render(
    <MemoryRouter initialEntries={['/comics/read/1002']}>
      <Routes>
        <Route path="/comics/read/:chapterId" element={<ComicReader />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('the reading settings (the gear)', () => {
  it('changes the comic reader’s theme, warmth and dim, and saves them once to the account', async () => {
    const fetchMock = comicServer({ ...READER_DEFAULTS, theme: 'light' });
    openComic();
    await screen.findByRole('img', { name: 'Page 1' });
    await vi.waitFor(() => expect(screen.getByTestId('comic-page')).toHaveStyle({ background: '#ffffff' }));
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Reading settings' }));
    const panel = screen.getByRole('group', { name: 'Reading settings' });
    // Comics have no text to change, so no book presets either.
    expect(within(panel).queryByRole('button', { name: 'Bigger text' })).not.toBeInTheDocument();
    expect(within(panel).queryByText('Font')).not.toBeInTheDocument();
    expect(within(panel).queryByRole('radiogroup', { name: 'Presets' })).not.toBeInTheDocument();
    await user.click(within(panel).getByRole('radio', { name: /Night/ }));
    expect(within(panel).getByRole('radio', { name: /Night/ })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByTestId('comic-page')).toHaveStyle({ background: '#000000' });
    fireEvent.change(within(panel).getByLabelText('Warmth'), { target: { value: '20' } });
    fireEvent.change(within(panel).getByLabelText('Warmth'), { target: { value: '40' } });
    fireEvent.change(within(panel).getByLabelText('Dim'), { target: { value: '50' } });
    expect(screen.getByTestId('warmth')).toHaveStyle({ opacity: '0.2' });
    expect(screen.getByTestId('dim')).toHaveStyle({ opacity: '0.5' });
    // The art isn't recoloured: the layers sit over the page, not in it.
    expect(screen.getByRole('img', { name: 'Page 1' }).style.filter).toBe('');
    await vi.waitFor(() => expect(patches(fetchMock)).toEqual([{ reader: { theme: 'night', warmth: 40, dim: 50 } }]),
      { timeout: 3000 });
    expect(window.localStorage.getItem(DEVICE_KEY)).toBeNull();
  });

  it('keeps the look on this device only when that is ticked', async () => {
    const fetchMock = comicServer({ ...READER_DEFAULTS, theme: 'sepia', warmth: 10 });
    openComic();
    await screen.findByRole('img', { name: 'Page 1' });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Reading settings' }));
    const panel = screen.getByRole('group', { name: 'Reading settings' });
    await vi.waitFor(() => expect(within(panel).getByRole('radio', { name: /Sepia/ })).toHaveAttribute('aria-checked', 'true'));
    await user.click(within(panel).getByLabelText('Just on this device'));
    expect(within(panel).getByText(/Kept here only/)).toBeInTheDocument();
    await user.click(within(panel).getByRole('radio', { name: /Black/ }));
    expect(JSON.parse(window.localStorage.getItem(DEVICE_KEY))).toEqual({ ...READER_DEFAULTS, theme: 'black', warmth: 10 });
    await new Promise((r) => setTimeout(r, 800));
    expect(patches(fetchMock)).toEqual([]);
    // Unticked, the account's look comes back.
    await user.click(within(panel).getByLabelText('Just on this device'));
    expect(window.localStorage.getItem(DEVICE_KEY)).toBeNull();
    expect(within(panel).getByRole('radio', { name: /Sepia/ })).toHaveAttribute('aria-checked', 'true');
  });

  it('has the comic options and a full screen', async () => {
    const fetchMock = comicServer();
    openComic();
    await screen.findByRole('img', { name: 'Page 1' });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Reading settings' }));
    const panel = screen.getByRole('group', { name: 'Reading settings' });
    await user.click(within(panel).getByRole('radio', { name: 'The width' }));
    await user.click(within(within(panel).getByRole('radiogroup', { name: 'Page order' })).getByRole('radio', { name: 'Right to left' }));
    expect(within(panel).getByRole('radiogroup', { name: 'This series' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Page 1' })).toHaveClass('w-full');
    await vi.waitFor(() => expect(patches(fetchMock)).toEqual([{ reader: { comic_fit: 'width', comic_direction: 'rtl' } }]),
      { timeout: 3000 });
    // Full screen from the panel: the bars go; a tap in the middle brings them back.
    await user.click(within(panel).getByRole('button', { name: 'Full screen' }));
    expect(screen.queryByText('Page 1 of 3')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('show the bars again');
    const pageBox = screen.getByTestId('comic-page');
    vi.spyOn(pageBox, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 300, height: 400 });
    fireEvent.click(pageBox, { clientX: 150, clientY: 200 });
    expect(await screen.findByText('Page 1 of 3')).toBeInTheDocument();
    // And the top bar's own Full screen button.
    await user.click(screen.getByRole('button', { name: 'Full screen' }));
    expect(screen.queryByText('Page 1 of 3')).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument();
  });

  it('opens with this device’s own look over the account’s', async () => {
    window.localStorage.setItem(DEVICE_KEY, JSON.stringify({ theme: 'eink', dim: 20 }));
    comicServer({ ...READER_DEFAULTS, theme: 'night' });
    openComic();
    await screen.findByRole('img', { name: 'Page 1' });
    expect(screen.getByTestId('comic-page')).toHaveStyle({ background: '#ffffff' });
    expect(screen.getByTestId('dim')).toHaveStyle({ opacity: '0.2' });
  });
});

describe('the Settings page and this device’s look', () => {
  it('says when this device keeps its own look, and can drop it', async () => {
    window.localStorage.setItem(DEVICE_KEY, JSON.stringify({ theme: 'night' }));
    vi.stubGlobal('fetch', vi.fn(() => reply(200, {
      player: {}, player_defaults: {}, reader: READER_DEFAULTS, reader_defaults: READER_DEFAULTS,
    })));
    const { engine } = makeEngine();
    render(
      <MemoryRouter>
        <PlayerProvider engine={engine}><ReadingSettings /></PlayerProvider>
      </MemoryRouter>,
    );
    const note = await screen.findByRole('note');
    expect(note).toHaveTextContent('This device keeps its own reading settings');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Edit Reading books' }));
    expect(screen.getByLabelText('Theme')).toHaveValue('dark');
    expect(screen.getByRole('option', { name: /E-Ink/ })).toBeInTheDocument();
    expect(screen.getByLabelText('Warmth')).toHaveAccessibleDescription('0 to 100%. Turns the page amber, in books and comics.');
    await userEvent.setup().click(within(note).getByRole('button', { name: /Use my account’s settings here too/ }));
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
    expect(window.localStorage.getItem(DEVICE_KEY)).toBeNull();
  });
});

describe('the account badge', () => {
  function renderMenu(onSignOut = vi.fn()) {
    render(
      <MemoryRouter>
        <p>Outside</p>
        <AccountMenu user={{ username: 'reader' }} onSignOut={onSignOut} />
      </MemoryRouter>,
    );
    return onSignOut;
  }

  it('shows the initial and closes on Esc or a click outside', async () => {
    const onSignOut = renderMenu();
    const user = userEvent.setup();
    const badge = screen.getByRole('button', { name: 'Account: reader' });
    expect(badge).toHaveTextContent('R');
    await user.click(badge);
    expect(screen.getByRole('menu', { name: 'Account' })).toBeInTheDocument();
    expect(screen.getByText('reader')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu', { name: 'Account' })).not.toBeInTheDocument();
    expect(badge).toHaveFocus();
    await user.click(badge);
    await user.click(screen.getByText('Outside'));
    expect(screen.queryByRole('menu', { name: 'Account' })).not.toBeInTheDocument();
    await user.click(badge);
    await user.click(screen.getByRole('menuitem', { name: 'Sign out' }));
    expect(onSignOut).toHaveBeenCalledTimes(1);
  });

  it('closes when one of its links is followed', async () => {
    renderMenu();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Account: reader' }));
    await user.click(screen.getByRole('menuitem', { name: 'Link a TV' }));
    expect(screen.queryByRole('menu', { name: 'Account' })).not.toBeInTheDocument();
  });
});
