import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import userEvent from '@testing-library/user-event';
import Connections from './pages/Connections.jsx';

const empty = (kind, name) => ({
  name,
  saved: false,
  saved_at: null,
  saved_by: null,
  checked_at: null,
  ok: false,
  detail: 'Not added yet.',
  url: kind === 'kavita' ? 'http://127.0.0.1:5000' : 'http://127.0.0.1:13378',
});
const NOTHING = { abs_admin: empty('abs_admin', 'Audiobookshelf admin key'), kavita: empty('kavita', 'Kavita key') };
const WORKING = {
  ...NOTHING,
  abs_admin: {
    ...NOTHING.abs_admin,
    saved: true,
    ok: true,
    saved_by: 'Robin',
    saved_at: 1765400000,
    checked_at: 1765400000,
    detail: 'Works. It acts as Robin (root).',
  },
};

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

describe('the Connections page', () => {
  it('shows both keys as not added', async () => {
    mockFetch({ 'GET /api/admin/connections': NOTHING });
    render(<MemoryRouter><Connections /></MemoryRouter>);
    expect(await screen.findByRole('heading', { name: 'Audiobookshelf admin key' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Kavita key' })).toBeInTheDocument();
    expect(screen.getAllByText('Not added')).toHaveLength(2);
    // Nothing saved yet: the paste boxes show without Edit.
    expect(screen.getAllByLabelText('Paste the key')).toHaveLength(2);
    expect(screen.queryByRole('button', { name: /^Edit/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument();
  });

  it('checks and saves a key, and never shows it again', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/connections': NOTHING,
      'PUT /api/admin/connections/abs_admin': WORKING,
    });
    render(<MemoryRouter><Connections /></MemoryRouter>);
    const user = userEvent.setup();
    const box = await screen.findByLabelText('Paste the key', { selector: '#key-abs_admin' });
    expect(box).toHaveAttribute('type', 'password');
    await user.type(box, '  secret-admin-key-123 ');
    await user.click(screen.getAllByRole('button', { name: 'Check and save' })[0]);
    // Saved: the card shows what's kept, never the key.
    expect(await screen.findByText('Connected')).toBeInTheDocument();
    const list = screen.getByLabelText('Audiobookshelf admin key, saved');
    expect(list).toHaveTextContent('Saved (hidden)');
    expect(list).not.toHaveTextContent('secret-admin-key-123');
    expect(screen.getByTestId('abs_admin-detail')).toHaveTextContent('Works. It acts as Robin (root).');
    await user.click(screen.getByRole('button', { name: 'Edit Audiobookshelf admin key' }));
    expect(screen.getByLabelText('Replace the key')).toHaveValue('');
    expect(screen.getByLabelText('Replace the key')).toHaveFocus();
    const call = fetchMock.mock.calls.find(([, init]) => init.method === 'PUT');
    expect(JSON.parse(call[1].body)).toEqual({ key: 'secret-admin-key-123' });
  });

  it('says why a key was turned down', async () => {
    mockFetch({
      'GET /api/admin/connections': NOTHING,
      'PUT /api/admin/connections/abs_admin': () =>
        reply(422, { detail: "This key belongs to kid, who isn't an Audiobookshelf admin." }),
    });
    render(<MemoryRouter><Connections /></MemoryRouter>);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Paste the key', { selector: '#key-abs_admin' }), 'kid-key-12345');
    await user.click(screen.getAllByRole('button', { name: 'Check and save' })[0]);
    expect(await screen.findByText(/isn't an Audiobookshelf admin/)).toHaveAttribute('role', 'alert');
  });

  it('checks again and removes a saved key', async () => {
    const broken = {
      ...WORKING,
      abs_admin: { ...WORKING.abs_admin, ok: false, detail: 'Audiobookshelf turned this key down.' },
    };
    mockFetch({
      'GET /api/admin/connections': WORKING,
      'POST /api/admin/connections/abs_admin/check': broken,
      'DELETE /api/admin/connections/abs_admin': NOTHING,
    });
    render(<MemoryRouter><Connections /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Edit Audiobookshelf admin key' }));
    await user.click(screen.getByRole('button', { name: 'Check again' }));
    expect(await screen.findByText('Not working')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Remove' }));
    expect(await screen.findAllByText('Not added')).toHaveLength(2);
  });

  it('connects Navidrome with an address, a user name and a password', async () => {
    const navidrome = { ...empty('navidrome', 'Navidrome'), url: null, username: null };
    const connected = {
      ...navidrome,
      saved: true,
      ok: true,
      saved_by: 'Robin',
      saved_at: 1765400000,
      checked_at: 1765400000,
      url: 'https://music.example.com',
      username: 'bookend',
      detail: 'Works. Navidrome 0.66.0, signed in as bookend; 2 artists.',
    };
    const fetchMock = mockFetch({
      'GET /api/admin/connections': { ...NOTHING, navidrome },
      'PUT /api/admin/connections/navidrome': { ...NOTHING, navidrome: connected },
    });
    render(<MemoryRouter><Connections /></MemoryRouter>);
    expect(await screen.findByRole('heading', { name: 'Navidrome' })).toBeInTheDocument();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Navidrome’s address'), 'https://music.example.com');
    await user.type(screen.getByLabelText('User name'), 'bookend');
    await user.type(screen.getByLabelText('Password'), 'not a real password');
    const buttons = screen.getAllByRole('button', { name: 'Check and save' });
    await user.click(buttons[buttons.length - 1]);
    const put = fetchMock.mock.calls.find(([url, init]) => url === '/api/admin/connections/navidrome' && init.method === 'PUT');
    expect(JSON.parse(put[1].body)).toEqual({ url: 'https://music.example.com', username: 'bookend', password: 'not a real password' });
    expect(await screen.findByText('Works. Navidrome 0.66.0, signed in as bookend; 2 artists.')).toBeInTheDocument();
    expect(screen.queryByDisplayValue('not a real password')).not.toBeInTheDocument();
  });
});
