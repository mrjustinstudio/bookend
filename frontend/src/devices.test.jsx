import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';
import { ago } from './format.js';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

const kid = { id: 2, username: 'kid', type: 'user', is_admin: false, can_download: false };
const connected = { app: 'Bookend', version: '0.1.0', audiobookshelf: { reachable: true, version: '2.38.0', error: null } };

function mockFetch(routes) {
  const all = {
    'GET /api/auth/status': { user: kid },
    'GET /api/libraries': [],
    'GET /api/system/status': connected,
    ...routes,
  };
  const fn = vi.fn((url, init = {}) => {
    const key = `${init.method || 'GET'} ${url}`;
    const handler = all[key];
    if (!handler) return reply(404, { detail: `no mock for ${key}` });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const renderAt = (path) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

describe('Link a TV', () => {
  it('sends the code and password, and says the TV is linked', async () => {
    const fetchMock = mockFetch({
      'POST /api/auth/tv/link': () => reply(200, { device: 'Living Room Apple TV' }),
    });
    renderAt('/link-tv');
    const user = userEvent.setup();
    const code = await screen.findByLabelText('Code on the TV');
    await user.type(code, 'bcdf-2345');
    expect(code).toHaveValue('BCDF-2345');
    await user.type(screen.getByLabelText('Your password'), 'kid password 1');
    await user.click(screen.getByRole('button', { name: 'Link this TV' }));
    expect(await screen.findByText('Living Room Apple TV is linked to your account.')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u]) => u === '/api/auth/tv/link');
    expect(JSON.parse(call[1].body)).toEqual({ code: 'BCDF-2345', password: 'kid password 1' });
  });

  it('fills in a code from the link and shows what went wrong', async () => {
    mockFetch({
      'POST /api/auth/tv/link': () => reply(400, { detail: "That password isn't right." }),
    });
    renderAt('/link-tv?code=BCDF-2345');
    const user = userEvent.setup();
    expect(await screen.findByLabelText('Code on the TV')).toHaveValue('BCDF-2345');
    expect(screen.getByRole('button', { name: 'Link this TV' })).toBeDisabled();
    await user.type(screen.getByLabelText('Your password'), 'wrong one');
    await user.click(screen.getByRole('button', { name: 'Link this TV' }));
    expect(await screen.findByRole('alert')).toHaveTextContent("That password isn't right.");
    // Still signed in, still on the page.
    expect(screen.getByLabelText('Code on the TV')).toHaveValue('BCDF-2345');
  });
});

describe('Your devices', () => {
  const now = Math.floor(Date.now() / 1000);
  const devices = [
    { id: 7, name: null, signed_in_at: now - 50, last_used_at: now, this_device: true },
    { id: 9, name: 'Living Room Apple TV', signed_in_at: now - 9000, last_used_at: now - 7200, this_device: false },
  ];

  it('lists them and signs one out', async () => {
    let list = devices;
    const fetchMock = mockFetch({
      'GET /api/auth/devices': () => reply(200, { devices: list }),
      'POST /api/auth/devices/9/sign-out': () => {
        list = devices.slice(0, 1);
        return reply(200, { ok: true, this_device: false });
      },
    });
    renderAt('/account');
    const user = userEvent.setup();
    const box = await screen.findByRole('list', { name: 'Your devices' });
    expect(await within(box).findByText('Living Room Apple TV')).toBeInTheDocument();
    expect(within(box).getByText('Web browser')).toBeInTheDocument();
    expect(within(box).getByText('This device')).toBeInTheDocument();
    expect(within(box).getByText('Last used 2 hours ago')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Sign out Living Room Apple TV' }));
    await waitFor(() => expect(within(box).queryByText('Living Room Apple TV')).not.toBeInTheDocument());
    expect(fetchMock.mock.calls.some(([u, i]) => u === '/api/auth/devices/9/sign-out' && i.method === 'POST')).toBe(true);
    expect(screen.getByRole('link', { name: 'Link a TV' })).toHaveAttribute('href', '/link-tv');
  });

  it('signing out this device goes back to sign-in', async () => {
    let signedIn = true;
    mockFetch({
      'GET /api/auth/status': () => reply(200, { user: signedIn ? kid : null }),
      'GET /api/auth/devices': { devices },
      'POST /api/auth/devices/7/sign-out': () => {
        signedIn = false;
        return reply(200, { ok: true, this_device: true });
      },
    });
    renderAt('/account');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Sign out Web browser (this device)' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument());
  });

  it('says how long ago in plain words', () => {
    expect(ago(1000, 1050)).toBe('just now');
    expect(ago(1000, 1000 + 5 * 60)).toBe('5 minutes ago');
    expect(ago(1000, 1000 + 3600)).toBe('1 hour ago');
    expect(ago(1000, 1000 + 3 * 86400)).toBe('3 days ago');
    expect(ago(2000, 1000)).toBe('just now');
  });
});
