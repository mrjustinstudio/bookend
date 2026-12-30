import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';
import Setup from './pages/Setup.jsx';
import Connections from './pages/Connections.jsx';
import { ToastProvider } from './components/States.jsx';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

const DEFAULTS = {
  'GET /api/libraries': [],
  'GET /api/system/status': { app: 'Bookend', version: '0.1.0', audiobookshelf: { reachable: true, version: '2.38.0', error: null } },
  'GET /api/auth/devices': { devices: [] },
};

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

afterEach(() => vi.unstubAllGlobals());

const admin = { id: 1, username: 'Robin', type: 'root', is_admin: true, can_download: true };
const kid = { id: 2, username: 'kid', type: 'user', is_admin: false, can_download: false };

const step = (id, title, state, optional = true) => ({ id, title, why: `What ${title} is for.`, optional, state });
const checklist = (extra = {}) => ({
  steps: [
    step('abs_admin', 'Audiobookshelf admin key', 'done', false),
    step('kavita', 'Kavita key', 'todo'),
    step('bindarr', 'Bindarr key', 'skipped'),
    step('navidrome', 'Navidrome', 'broken'),
    step('mail', 'Email, for Send to Kindle', 'done'),
    step('google_books', 'Google Books key', 'done'),
  ],
  left: 2, fresh: false, hidden: false, seen: true, ...extra,
});

const sent = (fn, key) => fn.mock.calls.filter(([url, init = {}]) => `${init.method || 'GET'} ${url}` === key);
const bodyOf = (call) => JSON.parse(call[1].body);

function renderSetup() {
  return render(
    <MemoryRouter>
      <ToastProvider><Setup /></ToastProvider>
    </MemoryRouter>,
  );
}

describe('the setup checklist page', () => {
  it('lists every step in order, with how it stands and where to set it up', async () => {
    const fn = mockFetch({ 'GET /api/admin/setup': checklist(), 'POST /api/admin/setup/seen': checklist() });
    renderSetup();
    const items = await screen.findAllByRole('listitem');
    expect(items.map((li) => within(li).getByRole('heading').textContent)).toEqual(
      ['Audiobookshelf admin key', 'Kavita key', 'Bindarr key', 'Navidrome', 'Email, for Send to Kindle', 'Google Books key']);
    // Done steps have nothing to press; the Audiobookshelf key can't be skipped.
    expect(within(items[0]).getByText('Done')).toBeInTheDocument();
    expect(within(items[0]).queryByRole('link')).not.toBeInTheDocument();
    expect(within(items[1]).getByText('To do')).toBeInTheDocument();
    expect(within(items[1]).getByRole('link', { name: 'Set it up' })).toHaveAttribute('href', '/connections#connect-kavita');
    expect(within(items[1]).getByRole('button', { name: 'Skip Kavita key' })).toBeInTheDocument();
    expect(within(items[2]).getByText('Skipped')).toBeInTheDocument();
    expect(within(items[2]).getByRole('button', { name: 'Don’t skip Bindarr key' })).toBeInTheDocument();
    expect(within(items[3]).getByText('Not working')).toBeInTheDocument();
    expect(within(items[3]).getByRole('link', { name: 'Fix it' })).toHaveAttribute('href', '/connections#connect-navidrome');
    expect(screen.getByText('2 steps left.')).toBeInTheDocument();
    // Opening it once stops a new Bookend bringing admins here by itself.
    await waitFor(() => expect(sent(fn, 'POST /api/admin/setup/seen')).toHaveLength(1));
  });

  it('skips a step, and counts it off', async () => {
    const after = checklist({ left: 1 });
    after.steps[1] = { ...after.steps[1], state: 'skipped' };
    const fn = mockFetch({
      'GET /api/admin/setup': checklist(), 'POST /api/admin/setup/seen': checklist(), 'POST /api/admin/setup/skip': after,
    });
    renderSetup();
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Skip Kavita key' }));
    expect(await screen.findByText('1 step left.')).toBeInTheDocument();
    expect(bodyOf(sent(fn, 'POST /api/admin/setup/skip')[0])).toEqual({ step: 'kavita', skipped: true });
    expect(screen.getByRole('button', { name: 'Don’t skip Kavita key' })).toBeInTheDocument();
    expect(await screen.findByText('Skipped Kavita key')).toBeInTheDocument();
  });

  it('hides the reminder, and says the list stays on Connections', async () => {
    const fn = mockFetch({
      'GET /api/admin/setup': checklist(), 'POST /api/admin/setup/seen': checklist(),
      'POST /api/admin/setup/hidden': checklist({ hidden: true }),
    });
    renderSetup();
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Hide the reminder' }));
    expect(await screen.findByRole('button', { name: 'Show the reminder again' })).toBeInTheDocument();
    expect(bodyOf(sent(fn, 'POST /api/admin/setup/hidden')[0])).toEqual({ on: true });
    expect(screen.getByText('Reminder hidden. This list stays on Connections.')).toBeInTheDocument();
  });

  it('says when setup is finished', async () => {
    const done = checklist({ left: 0 });
    done.steps = done.steps.map((s) => ({ ...s, state: 'done' }));
    mockFetch({ 'GET /api/admin/setup': done, 'POST /api/admin/setup/seen': done });
    renderSetup();
    expect(await screen.findByText('Setup is finished.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Hide the reminder' })).not.toBeInTheDocument();
  });

  it('shows why when the list can’t load', async () => {
    mockFetch({ 'GET /api/admin/setup': () => reply(502, { detail: 'Bookend isn’t answering.' }) });
    renderSetup();
    expect(await screen.findByText(/Bookend isn’t answering/)).toBeInTheDocument();
  });
});

const renderApp = (path) => render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);

describe('the "Setup not finished" strip', () => {
  it('shows admins how many steps are left, and hides', async () => {
    const fn = mockFetch({
      'GET /api/auth/status': { user: admin }, 'GET /api/admin/setup': checklist(),
      'POST /api/admin/setup/hidden': checklist({ hidden: true }),
    });
    renderApp('/library');
    const strip = (await screen.findByText('Setup not finished: 2 steps left.')).closest('[role="status"]');
    expect(within(strip).getByRole('link', { name: 'Continue setup' })).toHaveAttribute('href', '/setup');
    await userEvent.setup().click(within(strip).getByRole('button', { name: 'Hide the setup reminder' }));
    await waitFor(() => expect(screen.queryByText(/Setup not finished/)).not.toBeInTheDocument());
    expect(bodyOf(sent(fn, 'POST /api/admin/setup/hidden')[0])).toEqual({ on: true });
  });

  it('stays away once hidden or finished', async () => {
    mockFetch({ 'GET /api/auth/status': { user: admin }, 'GET /api/admin/setup': checklist({ hidden: true }) });
    const { unmount } = renderApp('/library');
    await screen.findByRole('group', { name: 'Admin' });
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/admin/setup', expect.anything()));
    expect(screen.queryByText(/Setup not finished/)).not.toBeInTheDocument();
    unmount();
    mockFetch({ 'GET /api/auth/status': { user: admin }, 'GET /api/admin/setup': checklist({ left: 0 }) });
    renderApp('/library');
    await screen.findByRole('group', { name: 'Admin' });
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/admin/setup', expect.anything()));
    expect(screen.queryByText(/Setup not finished/)).not.toBeInTheDocument();
  });

  it('is never asked for by everyone else', async () => {
    const fn = mockFetch({ 'GET /api/auth/status': { user: kid } });
    renderApp('/library');
    await screen.findByRole('group', { name: 'Library' });
    expect(sent(fn, 'GET /api/admin/setup')).toHaveLength(0);
    expect(screen.queryByText(/Setup not finished/)).not.toBeInTheDocument();
  });

  it('opens the checklist once on a brand-new Bookend', async () => {
    const fresh = checklist({ fresh: true, seen: false, left: 6 });
    fresh.steps = fresh.steps.map((s) => ({ ...s, state: 'todo' }));
    mockFetch({ 'GET /api/auth/status': { user: admin }, 'GET /api/admin/setup': fresh, 'POST /api/admin/setup/seen': fresh });
    renderApp('/');
    expect(await screen.findByRole('heading', { level: 1, name: 'Set up Bookend' })).toBeInTheDocument();
    expect(await screen.findByText('6 steps left.')).toBeInTheDocument();
  });

  it('lets the admin go Home from the checklist without being sent back', async () => {
    const fresh = checklist({ fresh: true, seen: false, left: 6 });
    fresh.steps = fresh.steps.map((s) => ({ ...s, state: 'todo' }));
    let seen = false;
    mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/admin/setup': () => reply(200, { ...fresh, seen }),
      'POST /api/admin/setup/seen': () => { seen = true; return reply(200, { ...fresh, seen }); },
    });
    renderApp('/');
    expect(await screen.findByRole('heading', { level: 1, name: 'Set up Bookend' })).toBeInTheDocument();
    await waitFor(() => expect(seen).toBe(true));
    await userEvent.setup().click(within(screen.getByRole('group', { name: 'Library' })).getByRole('link', { name: 'Home' }));
    expect(await screen.findByText('Setup not finished: 6 steps left.')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Set up Bookend' })).not.toBeInTheDocument();
  });

  it('leaves Home alone once the checklist has been opened', async () => {
    const fresh = checklist({ fresh: true, seen: true, left: 6 });
    mockFetch({ 'GET /api/auth/status': { user: admin }, 'GET /api/admin/setup': fresh });
    renderApp('/');
    expect(await screen.findByText('Setup not finished: 6 steps left.')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Set up Bookend' })).not.toBeInTheDocument();
  });
});

describe('the Connections page', () => {
  it('points to the checklist, and gives each card the address the checklist opens', async () => {
    const key = (name) => ({ name, saved: false, ok: false, detail: 'Not added yet.', url: 'http://made-up.test' });
    mockFetch({
      'GET /api/admin/connections': {
        abs_admin: key('Audiobookshelf admin key'), kavita: key('Kavita key'), bindarr: key('Bindarr key'),
        google_books: key('Google Books key'), navidrome: { ...key('Navidrome'), username: null },
      },
      'GET /api/admin/mail': { ready: false, providers: [], smtp_port: 587, smtp_security: 'starttls' },
    });
    const { container } = render(
      <MemoryRouter initialEntries={['/connections#connect-kavita']}>
        <ToastProvider><Connections /></ToastProvider>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('link', { name: 'setup checklist' })).toHaveAttribute('href', '/setup');
    for (const id of ['abs_admin', 'kavita', 'bindarr', 'google_books', 'navidrome']) {
      expect(container.querySelector(`#connect-${id}`)).not.toBeNull();
    }
    await waitFor(() => expect(container.querySelector('#connect-mail')).not.toBeNull());
  });
});
