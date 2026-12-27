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
    renderApp('/settings/about');
    expect(await screen.findByRole('alert')).toHaveTextContent("Can't reach Audiobookshelf");
  });

  it('hides admin pages from everyone else', async () => {
    mockFetch({ 'GET /api/auth/status': { user: kid }, 'GET /api/system/status': connected });
    renderApp('/logs');
    expect(await screen.findByText('Hi, kid')).toBeInTheDocument();
    expect(screen.queryByText('Logs')).not.toBeInTheDocument();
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
    expect(await screen.findByRole('alert')).toHaveTextContent("don't match");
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
    const menu = screen.getByRole('group', { name: 'Account' });
    for (const words of ['My account', 'Your devices', 'Link a TV']) {
      expect(within(menu).getByRole('link', { name: words })).toBeInTheDocument();
    }
    expect(within(menu).getByRole('link', { name: 'Your devices' })).toHaveAttribute('href', '/account#devices');
    await user.click(within(menu).getByRole('button', { name: 'Sign out' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument());
  });
});

describe('api', () => {
  it('turns server errors into readable messages', async () => {
    mockFetch({ 'GET /api/x': () => reply(403, { detail: 'Only admins can do that.' }) });
    await expect(api('/x')).rejects.toEqual(new ApiError(403, 'Only admins can do that.'));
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
    const tools = sidebar().getByRole('group', { name: 'Tools' });
    expect(within(tools).getAllByRole('link').map((a) => a.textContent.trim())).toEqual(['Matching', 'Chapters', 'Reports', 'Logs']);
    // Users and Connections moved into Settings.
    expect(sidebar().queryByRole('link', { name: 'Users' })).not.toBeInTheDocument();
    expect(sidebar().queryByRole('link', { name: 'Connections' })).not.toBeInTheDocument();
    expect(sidebar().getByRole('link', { name: 'Settings' })).toHaveAttribute('href', '/settings');
  });

  it('shows no Tools section to everyone else', async () => {
    mockFetch({ 'GET /api/auth/status': { user: { ...kid, sees_comics: true } } });
    renderApp('/');
    const library = await screen.findByRole('group', { name: 'Library' });
    expect(within(library).getByRole('link', { name: 'Comics' })).toHaveAttribute('href', '/comics');
    expect(sidebar().queryByRole('group', { name: 'Tools' })).not.toBeInTheDocument();
    expect(sidebar().queryByRole('link', { name: 'Logs' })).not.toBeInTheDocument();
  });

  it('opens Settings on the Player tab, each tab at its own address', async () => {
    mockFetch({ 'GET /api/auth/status': { user: kid }, ...settingsRoutes });
    renderApp('/settings');
    expect(await screen.findByRole('heading', { name: 'Settings' })).toBeInTheDocument();
    expect(tabs().getAllByRole('link').map((a) => a.textContent)).toEqual(['Player', 'Reading', 'About']);
    await waitFor(() => expect(tabs().getByRole('link', { name: 'Player' })).toHaveAttribute('aria-current', 'page'));
    expect(tabs().getByRole('link', { name: 'Reading' })).toHaveAttribute('href', '/settings/reading');
    expect(await screen.findByRole('button', { name: 'Edit Buttons' })).toBeInTheDocument();
    // On a phone a drop-down stands in for the tabs.
    expect(screen.getByRole('combobox', { name: 'Settings section' })).toHaveValue('player');
    // The website's version sits under every section's cards.
    expect(within(screen.getByRole('main')).getByText(/^Bookend \d+\.\d+\.\d+/)).toBeInTheDocument();
    await userEvent.setup().click(tabs().getByRole('link', { name: 'About' }));
    expect(tabs().getByRole('link', { name: 'About' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('combobox', { name: 'Settings section' })).toHaveValue('about');
    const server = await screen.findByLabelText('Server, saved');
    expect(server).toHaveTextContent('0.1.0');
    expect(server).toHaveTextContent('Version 2.38.0');
    expect(screen.getByText('Connected')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Install, connect apps/ })).toHaveAttribute('href', 'https://wiki.mrjustin.studio/bookend');
    expect(screen.getByRole('link', { name: /Report a bug/ })).toHaveAttribute('href', 'https://github.com/mrjustinstudio/bookend/issues');
  });

  it('gives admins the Users and Connections tabs', async () => {
    mockFetch({ 'GET /api/auth/status': { user: admin }, ...settingsRoutes });
    renderApp('/settings/connections');
    expect(await screen.findByRole('navigation', { name: 'Settings sections' })).toBeInTheDocument();
    expect(tabs().getAllByRole('link').map((a) => a.textContent)).toEqual(['Player', 'Reading', 'Users', 'Connections', 'About']);
    expect(tabs().getByRole('link', { name: 'Connections' })).toHaveAttribute('aria-current', 'page');
    const menu = screen.getByRole('combobox', { name: 'Settings section' });
    expect([...menu.options].map((o) => o.textContent)).toEqual(['Player', 'Reading', 'Users', 'Connections', 'About']);
    await userEvent.setup().selectOptions(menu, 'users');
    await waitFor(() => expect(tabs().getByRole('link', { name: 'Users' })).toHaveAttribute('aria-current', 'page'));
  });

  it('sends everyone else from an admin tab to the Player tab', async () => {
    mockFetch({ 'GET /api/auth/status': { user: kid }, ...settingsRoutes });
    renderApp('/settings/users');
    expect(await screen.findByRole('navigation', { name: 'Settings sections' })).toBeInTheDocument();
    await waitFor(() => expect(tabs().getByRole('link', { name: 'Player' })).toHaveAttribute('aria-current', 'page'));
    expect(tabs().queryByRole('link', { name: 'Users' })).not.toBeInTheDocument();
  });

  it.each([
    ['/users', 'Users'],
    ['/connections', 'Connections'],
  ])('still opens the old address %s, now in Settings', async (path, tab) => {
    mockFetch({ 'GET /api/auth/status': { user: admin }, ...settingsRoutes });
    renderApp(path);
    expect(await screen.findByRole('navigation', { name: 'Settings sections' })).toBeInTheDocument();
    await waitFor(() => expect(tabs().getByRole('link', { name: tab })).toHaveAttribute('aria-current', 'page'));
  });
});
