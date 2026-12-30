import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';
import { api, ApiError } from './api.js';

function reply(status, body) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const key = `${init.method || 'GET'} ${url}`;
    const handler = { ...DEFAULTS, ...routes }[key];
    if (!handler) return reply(404, { detail: `no mock for ${key}` });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const renderApp = (path = '/') =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

const admin = { id: 1, username: 'Robin', type: 'root', is_admin: true, can_download: true };
const kid = { id: 2, username: 'kid', type: 'user', is_admin: false, can_download: false };
const connected = {
  app: 'Bookend',
  version: '0.1.0',
  audiobookshelf: { reachable: true, version: '2.38.0', error: null },
};
// What every page may ask for; a test's own routes win.
const DEFAULTS = {
  'GET /api/libraries': [],
  'GET /api/system/status': connected,
  'GET /api/auth/devices': { devices: [] },
};

describe('App', () => {
  it("links to the server's privacy page from sign-in", async () => {
    mockFetch({ 'GET /api/auth/status': { user: null } });
    renderApp('/');
    // A plain link: the page comes from the server, open without signing in.
    expect(await screen.findByRole('link', { name: 'Privacy' })).toHaveAttribute('href', '/privacy');
  });

  it('says an Audiobookshelf admin signs in first on a new server', async () => {
    mockFetch({ 'GET /api/auth/status': { user: null, first_run: true } });
    renderApp('/');
    expect(await screen.findByRole('note')).toHaveTextContent(/sign in with an Audiobookshelf admin account/);
  });

  it('says nothing about a first sign-in once the server is set up', async () => {
    mockFetch({ 'GET /api/auth/status': { user: null, first_run: false } });
    renderApp('/');
    await screen.findByRole('link', { name: 'Privacy' });
    expect(screen.queryByRole('note')).toBeNull();
  });

  it('signs in with the Audiobookshelf account', async () => {
    let signedIn = false;
    const fetchMock = mockFetch({
      'GET /api/auth/status': () => reply(200, { user: signedIn ? admin : null }),
      'POST /api/auth/login': () => {
        signedIn = true;
        return reply(200, { user: admin });
      },
      'GET /api/system/status': connected,
    });
    renderApp();
    expect(await screen.findByText('Use your Audiobookshelf user name and password.')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('User name'), 'Robin');
    await user.type(screen.getByLabelText('Password'), 'correct horse');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByText('Hi, Robin')).toBeInTheDocument();
    expect(await screen.findByText(/Nothing here yet/)).toBeInTheDocument();
    const login = fetchMock.mock.calls.find(([u, i]) => u === '/api/auth/login' && i.method === 'POST');
    expect(JSON.parse(login[1].body)).toEqual({ username: 'Robin', password: 'correct horse' });
    expect(screen.getByText('Logs')).toBeInTheDocument();
  });

  it('shows the wrong-password message and clears the password', async () => {
    mockFetch({
      'GET /api/auth/status': { user: null },
      'POST /api/auth/login': () => reply(401, { detail: 'Wrong user name or password.' }),
    });
    renderApp();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('User name'), 'Robin');
    await user.type(screen.getByLabelText('Password'), 'nope nope');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong user name or password.');
    expect(screen.getByLabelText('Password')).toHaveValue('');
  });

  it('says when Audiobookshelf is unreachable', async () => {
    mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/system/status': {
        ...connected,
        audiobookshelf: { reachable: false, version: null, error: "Can't reach Audiobookshelf at http://x." },
      },
    });
    // The old Settings > About address opens My account's About.
    renderApp('/settings/about');
    const about = await screen.findByRole('region', { name: 'About' });
    await waitFor(() => expect(within(about).getByLabelText('About')).toHaveTextContent('AudiobookshelfNot reachable'));
    expect(within(about).getByLabelText('About')).toHaveTextContent('Version0.1.0');
    expect(within(about).getByRole('link', { name: /Install, connect apps/ })).toHaveAttribute('href', 'https://wiki.mrjustin.studio/bookend');
    expect(within(about).getByRole('link', { name: /Report a bug/ })).toHaveAttribute('href', 'https://github.com/mrjustinstudio/bookend/issues');
    // System > Status is for admins, so it isn't offered here.
    expect(within(about).queryByRole('link', { name: 'System, Status' })).not.toBeInTheDocument();
  });

  it('tells everyone else an admin page is for admins, and keeps it out of the menu', async () => {
    mockFetch({ 'GET /api/auth/status': { user: kid }, 'GET /api/system/status': connected });
    renderApp('/logs');
    expect(await screen.findByRole('alert')).toHaveTextContent('Only admins can open Logs');
    expect(screen.getByRole('link', { name: 'Go to Home' })).toHaveAttribute('href', '/');
    expect(screen.queryByRole('link', { name: 'Logs' })).not.toBeInTheDocument();
  });

  it('says why a kind is missing: not set up, or not turned on', async () => {
    const admin = { ...kid, is_admin: true, kinds: ['audiobooks'], server_kinds: ['audiobooks', 'ebooks', 'podcasts'] };
    mockFetch({ 'GET /api/auth/status': { user: admin } });
    const { unmount } = renderApp('/comics');
    expect(await screen.findByRole('note')).toHaveTextContent('Comics need Kavita');
    expect(screen.getByRole('link', { name: 'Connect Kavita' })).toHaveAttribute('href', '/connections');
    unmount();
    mockFetch({ 'GET /api/auth/status': { user: { ...kid, kinds: ['audiobooks'], server_kinds: ['audiobooks', 'music'] } } });
    renderApp('/music');
    expect(await screen.findByRole('alert')).toHaveTextContent("Music isn't turned on for you");
  });

  it('shows a page for an address that is not one', async () => {
    mockFetch({ 'GET /api/auth/status': { user: kid } });
    renderApp('/no-such-place');
    expect(await screen.findByRole('alert')).toHaveTextContent("There's no page here");
  });

  it('shows a Kids label on a kid profile', async () => {
    mockFetch({ 'GET /api/auth/status': { user: { ...kid, max_rating: 'kids' } } });
    renderApp('/');
    // (The account badge is in both the wide and the phone top bars.)
    expect((await screen.findAllByRole('button', { name: 'Account: kid (Kids profile)' }))[0]).toBeInTheDocument();
    expect(screen.getAllByText('Kids')[0]).toBeInTheDocument();
  });

  it('changes the password and says how many devices were signed out', async () => {
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: kid },
      'POST /api/auth/password': () => reply(200, { user: kid, signed_out_devices: 2 }),
    });
    renderApp('/account');
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Current password'), 'old password');
    await user.type(screen.getByLabelText('New password'), 'new password 1');
    await user.type(screen.getByLabelText('New password again'), 'new password 1');
    await user.click(screen.getByRole('button', { name: 'Change password' }));
    expect(await screen.findByText('Password changed. 2 other devices were signed out.')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u, i]) => u === '/api/auth/password' && i.method === 'POST');
    expect(JSON.parse(call[1].body)).toEqual({ current_password: 'old password', new_password: 'new password 1' });
  });

  it("won't send two different new passwords", async () => {
    const fetchMock = mockFetch({ 'GET /api/auth/status': { user: kid } });
    renderApp('/account');
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Current password'), 'old password');
    await user.type(screen.getByLabelText('New password'), 'new password 1');
    await user.type(screen.getByLabelText('New password again'), 'new password 2');
    await user.click(screen.getByRole('button', { name: 'Change password' }));
    expect(await screen.findByText(/don't match/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => u === '/api/auth/password')).toBe(false);
  });

  it('tells guests they cannot change their password', async () => {
    mockFetch({ 'GET /api/auth/status': { user: { ...kid, type: 'guest' } } });
    renderApp('/account');
    expect(await screen.findByText("Guest accounts can't change their password.")).toBeInTheDocument();
  });

  it('signs out', async () => {
    let signedIn = true;
    mockFetch({
      'GET /api/auth/status': () => reply(200, { user: signedIn ? kid : null }),
      'GET /api/system/status': connected,
      'POST /api/auth/logout': () => {
        signedIn = false;
        return reply(200, { ok: true });
      },
    });
    renderApp();
    const user = userEvent.setup();
    // Sign out is under the round badge at the top right (one for phones, one for wide screens).
    const [badge] = await screen.findAllByRole('button', { name: /^Account: / });
    expect(badge).toHaveTextContent(/^[A-Z?]$/);
    await user.click(badge);
    const menu = screen.getByRole('menu', { name: 'Account' });
    for (const words of ['My account', 'Your devices', 'Link a TV']) {
      expect(within(menu).getByRole('menuitem', { name: words })).toBeInTheDocument();
    }
    expect(within(menu).getByRole('menuitem', { name: 'Your devices' })).toHaveAttribute('href', '/account#devices');
    await user.click(within(menu).getByRole('menuitem', { name: 'Sign out' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument());
  });
});

describe('api', () => {
  it('turns server errors into readable messages', async () => {
    mockFetch({ 'GET /api/x': () => reply(403, { detail: 'Only admins can do that.' }) });
    await expect(api('/x')).rejects.toEqual(new ApiError(403, 'Only admins can do that.', '/x'));
    mockFetch({ 'GET /api/y': () => reply(422, { detail: [{ msg: 'bad' }] }) });
    await expect(api('/y')).rejects.toThrow('Please check what you typed.');
  });
});

describe('the sidebar and Settings', () => {
  const settingsRoutes = {
    'GET /api/me/settings': { player: {}, player_defaults: {}, reader: {}, reader_defaults: {} },
    'GET /api/admin/users': { users: [], libraries: [] },
    'GET /api/admin/connections': {},
  };
  const tabs = () => within(screen.getByRole('navigation', { name: 'Settings sections' }));
  const sidebar = () => within(screen.getByRole('complementary', { name: 'Sidebar' }));

  it('puts the admin tools in their own section, and Settings at the bottom', async () => {
    mockFetch({ 'GET /api/auth/status': { user: admin } });
    renderApp('/');
    const library = await screen.findByRole('group', { name: 'Library' });
    expect(within(library).getAllByRole('link').map((a) => a.textContent)).toEqual(['Home', 'Library', 'Collections', 'Search']);
    const tools = sidebar().getByRole('group', { name: 'Admin' });
    expect(within(tools).getAllByRole('link').map((a) => a.textContent.trim())).toEqual(
      ['Users', 'Connections', 'Backups', 'Matching', 'Chapters', 'Problems', 'Ratings', 'Logs', 'System']);
    expect(within(tools).getByRole('link', { name: 'Users' })).toHaveAttribute('href', '/users');
    expect(within(tools).getByRole('link', { name: 'Backups' })).toHaveAttribute('href', '/backups');
    expect(sidebar().getByRole('link', { name: 'Settings' })).toHaveAttribute('href', '/settings');
  });

  it('shows no Admin section to everyone else', async () => {
    mockFetch({ 'GET /api/auth/status': { user: { ...kid, sees_comics: true } } });
    renderApp('/');
    const library = await screen.findByRole('group', { name: 'Library' });
    expect(within(library).getByRole('link', { name: 'Comics' })).toHaveAttribute('href', '/comics');
    expect(sidebar().queryByRole('group', { name: 'Admin' })).not.toBeInTheDocument();
    expect(sidebar().queryByRole('link', { name: 'Logs' })).not.toBeInTheDocument();
  });

  it('opens Settings on the Player tab, each tab at its own address', async () => {
    mockFetch({ 'GET /api/auth/status': { user: kid }, ...settingsRoutes });
    renderApp('/settings');
    expect(await screen.findByRole('heading', { name: 'Settings' })).toBeInTheDocument();
    expect(tabs().getAllByRole('link').map((a) => a.textContent)).toEqual(['Player', 'Reading', 'Appearance']);
    await waitFor(() => expect(tabs().getByRole('link', { name: 'Player' })).toHaveAttribute('aria-current', 'page'));
    expect(tabs().getByRole('link', { name: 'Reading' })).toHaveAttribute('href', '/settings/reading');
    expect(await screen.findByRole('button', { name: 'Edit Buttons' })).toBeInTheDocument();
    // On a phone a drop-down stands in for the tabs.
    expect(screen.getByRole('combobox', { name: 'Settings section' })).toHaveValue('player');
    // The website's version sits under every section's cards.
    expect(within(screen.getByRole('main')).getByText(/^Bookend \d+\.\d+\.\d+/)).toBeInTheDocument();
  });

  it('shows admins every server Bookend uses on System > Status, and what is wrong', async () => {
    mockFetch({
      'GET /api/auth/status': { user: admin },
      ...settingsRoutes,
      'GET /api/system/status': {
        ...connected,
        ok: false,
        database: { reachable: true, size: 2_400_000, schema_version: 1 },
        kavita: { set_up: true, reachable: false, detail: 'Can’t reach Kavita.' },
        bindarr: { set_up: false, reachable: null, detail: 'Not set up.' },
        navidrome: { set_up: true, reachable: true, detail: 'Navidrome 0.66.0' },
        google_books: { set_up: true, ok: false, checked_at: 1767000000, detail: 'Google turned this key down.' },
        mail: { set_up: true },
        backups: { last: null, count: 0, daily: true, keep: 7 },
        server: {
          runtime: 'Python 3.13.1 on Linux', data_folder: '/data', log_folder: '/data/logs',
          disk: { free: 50_000_000_000, total: 100_000_000_000 },
        },
        updates: {
          enabled: true, running: '0.9.0', latest: '1.0.0', newer: true,
          url: 'https://github.com/mrjustinstudio/bookend/releases/tag/v1.0.0',
          releases_url: 'https://github.com/mrjustinstudio/bookend/releases',
        },
      },
    });
    renderApp('/system');
    const health = await screen.findByLabelText('Health, checked');
    expect(screen.getByRole('navigation', { name: 'System pages' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Status' })).toHaveAttribute('aria-current', 'page');
    expect(health).toHaveTextContent('DatabaseWorking');
    expect(health).toHaveTextContent('AudiobookshelfVersion 2.38.0');
    expect(health).toHaveTextContent('KavitaNot reachable');
    expect(health).toHaveTextContent('BindarrNot set up');
    expect(health).toHaveTextContent('NavidromeConnected');
    expect(health).toHaveTextContent('Google BooksKey not working');
    expect(health).toHaveTextContent('MailSet up');
    expect(screen.getByText('Needs a look')).toBeInTheDocument();
    const alerts = screen.getAllByRole('alert').map((a) => a.textContent);
    expect(alerts).toEqual(['Kavita: Can’t reach Kavita.', 'Google Books: Google turned this key down.']);
    expect(screen.getByRole('link', { name: 'Check the connections' })).toHaveAttribute('href', '/connections');
    const about = screen.getByLabelText('About, saved');
    expect(about).toHaveTextContent('Version0.1.0');
    expect(about).toHaveTextContent('DatabaseVersion 1, 2.4 MB');
    expect(within(about).getByRole('link', { name: 'None yet' })).toHaveAttribute('href', '/backups');
    // What's new opens System > Updates inside the app (DESIGN-RULES A7.3).
    expect(within(about).getByRole('link', { name: /Bookend 1.0.0 is out/ })).toHaveAttribute('href', '/system/updates');
    expect(about).toHaveTextContent('Runs onPython 3.13.1 on Linux');
    expect(about).toHaveTextContent('Data folder/data');
    expect(about).toHaveTextContent('Log files/data/logs');
    expect(screen.getByLabelText('Disk space, checked')).toHaveTextContent('Free50.0 GB of 100 GB');
    expect(screen.queryByText('Nearly full')).not.toBeInTheDocument();
    // The sidebar's System opens here.
    expect(screen.getByRole('link', { name: /^System/ })).toHaveAttribute('href', '/system');
  });

  it('warns when the disk is nearly full, and says 0 bytes when it is full', async () => {
    mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/system/status': {
        ...connected, ok: true, database: { reachable: true, size: 0, schema_version: 5 },
        kavita: { set_up: false }, bindarr: { set_up: false },
        server: { runtime: 'Python 3.13.1 on Linux', data_folder: '/data', log_folder: null, disk: { free: 0, total: 100_000_000_000 } },
      },
    });
    renderApp('/system/status');
    expect(await screen.findByLabelText('Disk space, checked')).toHaveTextContent('Free0 bytes of 100 GB');
    expect(screen.getByText('Nearly full')).toBeInTheDocument();
    expect(screen.getByLabelText('About, saved')).toHaveTextContent('DatabaseVersion 5, 0 bytes');
    expect(screen.getByLabelText('About, saved')).not.toHaveTextContent('Log files');
  });

  it('leaves Appearance out inside the phone app, which has its own', async () => {
    window.sessionStorage.setItem('bookend.inApp', '1');
    try {
      mockFetch({ 'GET /api/auth/status': { user: kid }, ...settingsRoutes });
      renderApp('/settings/player');
      expect(await screen.findByRole('navigation', { name: 'Settings sections' })).toBeInTheDocument();
      expect(tabs().getAllByRole('link').map((a) => a.textContent)).toEqual(['Player', 'Reading']);
    } finally {
      window.sessionStorage.clear();
    }
  });

  it('keeps Settings to each person’s own choices, for admins too', async () => {
    mockFetch({ 'GET /api/auth/status': { user: admin }, ...settingsRoutes });
    renderApp('/settings/player');
    expect(await screen.findByRole('navigation', { name: 'Settings sections' })).toBeInTheDocument();
    expect(tabs().getAllByRole('link').map((a) => a.textContent)).toEqual(['Player', 'Reading', 'Appearance']);
    const menu = screen.getByRole('combobox', { name: 'Settings section' });
    expect([...menu.options].map((o) => o.textContent)).toEqual(['Player', 'Reading', 'Appearance']);
  });

  it('tells everyone else an Admin page is for admins', async () => {
    mockFetch({ 'GET /api/auth/status': { user: kid }, ...settingsRoutes });
    renderApp('/users');
    expect(await screen.findByText('Only admins can open Users')).toBeInTheDocument();
  });

  it.each([
    ['/settings/users', 'Users', '/users'],
    ['/settings/connections', 'Connections', '/connections'],
    ['/settings/backups', 'Backups', '/backups'],
  ])('still opens the old address %s, now under Admin', async (path, title, now) => {
    mockFetch({
      'GET /api/auth/status': { user: admin }, ...settingsRoutes,
      'GET /api/admin/backups': { backups: [], settings: { daily: true, keep: 7 }, keep_most: 30, warning: '' },
      'GET /api/admin/updates': { enabled: false, running: '0.9.0', releases_url: '' },
    });
    renderApp(path);
    expect(await screen.findByRole('heading', { level: 1, name: title })).toBeInTheDocument();
    const admin_ = within(sidebar().getByRole('group', { name: 'Admin' }));
    await waitFor(() => expect(admin_.getByRole('link', { name: title })).toHaveAttribute('href', now));
    expect(admin_.getByRole('link', { name: title })).toHaveAttribute('aria-current', 'page');
    expect(screen.queryByRole('navigation', { name: 'Settings sections' })).not.toBeInTheDocument();
  });
});
