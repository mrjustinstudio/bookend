import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import AccountMenu, { people } from './components/AccountMenu.jsx';
import Shortcuts, { SEARCH_BOX_ID } from './components/Shortcuts.jsx';
import Stopping, { ASK_EVERY_MS, GIVE_UP_MS } from './components/Stopping.jsx';
import { LOOK_KEY } from './look.js';
import Search from './pages/Search.jsx';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const key = `${init.method || 'GET'} ${url}`;
    const handler = routes[key];
    if (!handler) return reply(404, { detail: `no mock for ${key}` });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const life = (over = {}) => ({
  in_container: true, can_restart: true, can_shut_down: false, playing_now: 0, started: 'old', ...over,
});

function renderMenu(user = { username: 'reader' }, onSignOut = vi.fn(), onChanged = vi.fn()) {
  render(
    <MemoryRouter>
      <Shortcuts />
      <AccountMenu user={user} onSignOut={onSignOut} onChanged={onChanged} />
    </MemoryRouter>,
  );
  return onSignOut;
}

const items = () => [...screen.getByRole('menu', { name: 'Account' }).querySelectorAll('[role^="menuitem"]')]
  .map((el) => el.textContent.replace('✓', '').replace(/\?$/, ''));

afterEach(() => {
  vi.useRealTimers();
  window.localStorage.clear();
});

describe('the account menu', () => {
  it('lists the person’s own things, the theme, the language, the keys and Sign out, in that order', async () => {
    const fetch = mockFetch({});
    renderMenu();
    await userEvent.click(screen.getByRole('button', { name: 'Account: reader' }));
    expect(items()).toEqual(['My account', 'Your devices', 'Link a TV', 'System', 'Light', 'Dark',
      'Language', 'Keyboard shortcuts', 'Sign out']);
    // Not an admin: nothing asked about restarting.
    expect(fetch).not.toHaveBeenCalled();
  });

  it('moves with the arrow keys, Home and End, and Esc goes back to the badge', async () => {
    mockFetch({});
    renderMenu();
    const user = userEvent.setup();
    const badge = screen.getByRole('button', { name: 'Account: reader' });
    expect(badge).toHaveAttribute('aria-haspopup', 'menu');
    await user.click(badge);
    expect(screen.getByRole('menuitem', { name: 'My account' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Your devices' })).toHaveFocus();
    await user.keyboard('{ArrowUp}{ArrowUp}');
    expect(screen.getByRole('menuitem', { name: 'Sign out' })).toHaveFocus();
    await user.keyboard('{Home}');
    expect(screen.getByRole('menuitem', { name: 'My account' })).toHaveFocus();
    await user.keyboard('{End}');
    expect(screen.getByRole('menuitem', { name: 'Sign out' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(badge).toHaveFocus();
  });

  it('picks a language for the account in its own list', async () => {
    const fetch = mockFetch({ 'PUT /api/me/language': (init) => reply(200, { user: { username: 'reader', language: JSON.parse(init.body).language } }) });
    const onChanged = vi.fn();
    renderMenu({ username: 'reader', language: null }, vi.fn(), onChanged);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Account: reader' }));
    await user.click(screen.getByRole('menuitem', { name: /^Language/ }));
    // Its own list: Back first (with the focus), then the browser's own language and each one by its own name.
    expect(screen.getByRole('menuitem', { name: 'Back' })).toHaveFocus();
    expect(items()).toEqual(['Back', 'Same as this browser', 'English', 'Español', 'Français', 'Deutsch',
      'Português (Brasil)']);
    expect(screen.getByRole('menuitemradio', { name: /Same as this browser/ })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('menuitemradio', { name: 'Deutsch' })).toHaveAttribute('lang', 'de');
    expect(screen.getByText('Saved with your account, so every device you sign in on uses it.')).toBeInTheDocument();
    await user.click(screen.getByRole('menuitemradio', { name: 'Deutsch' }));
    const call = fetch.mock.calls.find(([u, i]) => u === '/api/me/language' && i.method === 'PUT');
    expect(JSON.parse(call[1].body)).toEqual({ language: 'de' });
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('shows the language saved on the account, goes back, and says when it can’t save', async () => {
    mockFetch({ 'PUT /api/me/language': () => reply(503, { detail: 'Bookend is busy.' }) });
    const onChanged = vi.fn();
    renderMenu({ username: 'reader', language: 'fr' }, vi.fn(), onChanged);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Account: reader' }));
    expect(screen.getByRole('menuitem', { name: /^Language/ })).toHaveTextContent('Français');
    await user.click(screen.getByRole('menuitem', { name: /^Language/ }));
    expect(screen.getByRole('menuitemradio', { name: /Français/ })).toHaveAttribute('aria-checked', 'true');
    await user.click(screen.getByRole('menuitemradio', { name: /Same as this browser/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Bookend is busy.');
    expect(onChanged).not.toHaveBeenCalled();
    await user.click(screen.getByRole('menuitem', { name: 'Back' }));
    expect(screen.getByRole('menuitem', { name: 'My account' })).toHaveFocus();
    // Closing and opening again starts on the main list.
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: 'Account: reader' }));
    expect(screen.getByRole('menuitem', { name: 'My account' })).toBeInTheDocument();
  });

  it('changes the theme for this browser', async () => {
    mockFetch({});
    renderMenu();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Account: reader' }));
    expect(screen.getByRole('menuitemradio', { name: 'System' })).toHaveAttribute('aria-checked', 'true');
    await user.click(screen.getByRole('menuitemradio', { name: 'Light' }));
    expect(screen.getByRole('menuitemradio', { name: 'Light' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('menuitemradio', { name: 'System' })).toHaveAttribute('aria-checked', 'false');
    expect(window.localStorage.getItem(LOOK_KEY)).toBe('light');
  });

  it('opens the keyboard shortcuts', async () => {
    mockFetch({});
    renderMenu();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Account: reader' }));
    await user.click(screen.getByRole('menuitem', { name: /Keyboard shortcuts/ }));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(screen.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeInTheDocument();
  });

  it('lets an admin restart Bookend, saying how many people are playing', async () => {
    const restart = vi.fn(() => reply(200, { stopping: true, started: 'old' }));
    mockFetch({ 'GET /api/system/lifecycle': life({ playing_now: 2 }), 'POST /api/system/restart': restart });
    renderMenu({ username: 'Admin', is_admin: true });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Account: Admin' }));
    await screen.findByRole('menuitem', { name: 'Restart' });
    expect(items()).toEqual(['My account', 'Your devices', 'Link a TV', 'System', 'Light', 'Dark',
      'Language', 'Keyboard shortcuts', 'Restart', 'Sign out']);
    await user.click(screen.getByRole('menuitem', { name: 'Restart' }));
    const ask = screen.getByRole('alertdialog', { name: 'Restart Bookend?' });
    expect(ask).toHaveAccessibleDescription(/^2 people are playing something now\. Bookend stops for everyone/);
    expect(restart).not.toHaveBeenCalled();
    await user.click(within(ask).getByRole('button', { name: 'Restart' }));
    expect(restart).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole('dialog', { name: 'Restarting…' })).toBeInTheDocument();
  });

  it('also offers Shut down where Bookend runs outside a container', async () => {
    const shutDown = vi.fn(() => reply(200, { stopping: true, started: 'old' }));
    mockFetch({
      'GET /api/system/lifecycle': life({ in_container: false, can_restart: true, can_shut_down: true }),
      'POST /api/system/shutdown': shutDown,
    });
    renderMenu({ username: 'Admin', is_admin: true });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Account: Admin' }));
    const shutDownItem = await screen.findByRole('menuitem', { name: 'Shut down' });
    const names = [...document.querySelectorAll('[role="menuitem"]')].map((el) => el.textContent.trim());
    expect(names.slice(-3)).toEqual(['Restart', 'Shut down', 'Sign out']);
    await user.click(shutDownItem);
    const ask = screen.getByRole('alertdialog', { name: 'Shut down Bookend?' });
    expect(ask).toHaveAccessibleDescription(/^Nobody is playing anything now\./);
    await user.click(within(ask).getByRole('button', { name: 'Shut down' }));
    expect(shutDown).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole('dialog', { name: 'Bookend has stopped' })).toBeInTheDocument();
  });

  it('keeps the dialog open with the reason when Bookend says no', async () => {
    mockFetch({
      'GET /api/system/lifecycle': life(),
      'POST /api/system/restart': () => reply(403, { detail: 'Only admins can do that.' }),
    });
    renderMenu({ username: 'Admin', is_admin: true });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Account: Admin' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Restart' }));
    await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Restart' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Only admins can do that.');
    expect(screen.queryByRole('dialog', { name: 'Restarting…' })).not.toBeInTheDocument();
  });

  it('words the count', () => {
    expect(people(1)).toBe('1 person is');
    expect(people(3)).toBe('3 people are');
  });
});

describe('after Restart', () => {
  it('reloads the page by itself once Bookend has started again', async () => {
    vi.useFakeTimers();
    let started = 'old';
    mockFetch({ 'GET /api/system/lifecycle': () => reply(200, life({ started })) });
    const reload = vi.fn();
    render(<Stopping kind="restart" started="old" reload={reload} />);
    expect(screen.getByRole('dialog', { name: 'Restarting…' })).toHaveFocus();
    await act(() => vi.advanceTimersByTimeAsync(ASK_EVERY_MS));
    expect(reload).not.toHaveBeenCalled();
    started = 'new';
    await act(() => vi.advanceTimersByTimeAsync(ASK_EVERY_MS));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('says so when Bookend takes too long, with a Reload button', async () => {
    vi.useFakeTimers();
    let clock = 0;
    mockFetch({ 'GET /api/system/lifecycle': () => Promise.reject(new TypeError('Failed to fetch')) });
    const reload = vi.fn();
    render(<Stopping kind="restart" started="old" reload={reload} now={() => clock} />);
    clock = GIVE_UP_MS;
    await act(() => vi.advanceTimersByTimeAsync(ASK_EVERY_MS));
    expect(screen.getByRole('dialog', { name: 'Bookend hasn’t come back yet' })).toBeInTheDocument();
    vi.useRealTimers();
    await userEvent.click(screen.getByRole('button', { name: 'Reload' }));
    expect(reload).toHaveBeenCalledTimes(1);
  });
});

function Where() {
  const { pathname, state } = useLocation();
  return <p data-testid="where">{pathname}{state && state.focusSearch ? ' (focus)' : ''}</p>;
}

function renderKeys(at = '/') {
  render(
    <MemoryRouter initialEntries={[at]}>
      <Shortcuts />
      <input aria-label="Notes" />
      <Routes>
        <Route path="*" element={<Where />} />
      </Routes>
      {at === '/search' && <input id={SEARCH_BOX_ID} aria-label="Search" />}
    </MemoryRouter>,
  );
}

describe('the keyboard shortcuts', () => {
  it('? lists the keys, and Esc closes the list', async () => {
    renderKeys();
    const user = userEvent.setup();
    await user.keyboard('?');
    const list = screen.getByRole('dialog', { name: 'Keyboard shortcuts' });
    expect(within(list).getByRole('heading', { name: 'Reading a comic' })).toBeInTheDocument();
    expect(within(list).getByRole('button', { name: 'Close' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('leaves ? and / alone while typing', async () => {
    renderKeys();
    const user = userEvent.setup();
    await user.click(screen.getByRole('textbox', { name: 'Notes' }));
    await user.keyboard('?/');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/');
    expect(screen.getByRole('textbox', { name: 'Notes' })).toHaveValue('?/');
  });

  it('/ and Ctrl K go to Search, ready to type', async () => {
    renderKeys();
    const user = userEvent.setup();
    await user.keyboard('/');
    expect(screen.getByTestId('where')).toHaveTextContent('/search (focus)');
  });

  it('Ctrl K works even while typing', async () => {
    renderKeys();
    const user = userEvent.setup();
    await user.click(screen.getByRole('textbox', { name: 'Notes' }));
    await user.keyboard('{Control>}k{/Control}');
    expect(screen.getByTestId('where')).toHaveTextContent('/search (focus)');
  });

  it('on the search page, / puts you in the box', async () => {
    renderKeys('/search');
    const user = userEvent.setup();
    await user.keyboard('/');
    expect(screen.getByRole('textbox', { name: 'Search' })).toHaveFocus();
  });

  it('the search page takes the focus when the keys bring you there', async () => {
    mockFetch({});
    render(
      <MemoryRouter initialEntries={[{ pathname: '/search', state: { focusSearch: true } }]}>
        <Search user={{ username: 'reader' }} />
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByRole('searchbox', { name: 'Search' })).toHaveFocus());
  });
});
