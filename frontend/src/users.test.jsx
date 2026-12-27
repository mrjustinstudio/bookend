import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import Users from './pages/Users.jsx';
import Account from './pages/Account.jsx';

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

const bodyOf = (fetchMock, method, url) => {
  const call = fetchMock.mock.calls.find(([u, init = {}]) => u === url && init.method === method);
  return call && JSON.parse(call[1].body);
};

const LIBRARIES = [
  { id: 'lib-audio', name: 'Audiobooks', kind: 'book' },
  { id: 'lib-ebooks', name: 'eBooks', kind: 'book' },
];
const person = (over) => ({
  type: 'user',
  is_active: true,
  can_download: false,
  libraries: null,
  comics: false,
  last_seen: null,
  uses_bookend: false,
  ...over,
});
const ROBIN = person({ id: 'u-root', username: 'Robin', type: 'root', comics: true, uses_bookend: true });
const KID = person({ id: 'u-kid', username: 'kid', libraries: ['lib-audio'] });
const ME = { id: 1, abs_user_id: 'u-root', username: 'Robin', type: 'root', is_admin: true };

function renderUsers() {
  return render(
    <MemoryRouter>
      <Users user={ME} />
    </MemoryRouter>,
  );
}

describe('the Users page', () => {
  it('lists people and what they can use', async () => {
    mockFetch({ 'GET /api/admin/users': { users: [ROBIN, KID], libraries: LIBRARIES } });
    renderUsers();
    expect(await screen.findByText('kid')).toBeInTheDocument();
    expect(screen.getByText('1 of 2 libraries')).toBeInTheDocument();
    expect(screen.getByText('(you)')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Change' })).toHaveLength(2);
  });

  it('points to Connections when the admin key is missing', async () => {
    mockFetch({
      'GET /api/admin/users': () =>
        reply(503, { detail: 'This needs the Audiobookshelf admin key. An admin can add it in Settings, under Connections.' }),
    });
    renderUsers();
    expect(await screen.findByRole('alert')).toHaveTextContent('Audiobookshelf admin key');
    expect(screen.getByRole('link', { name: 'Open Connections' })).toHaveAttribute('href', '/settings/connections');
  });

  it('adds someone with chosen libraries', async () => {
    const nana = person({ id: 'u-nana', username: 'nana', libraries: ['lib-ebooks'], comics: true });
    const fetchMock = mockFetch({
      'GET /api/admin/users': { users: [ROBIN], libraries: LIBRARIES },
      'POST /api/admin/users': nana,
    });
    renderUsers();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('User name'), ' nana ');
    await user.type(screen.getByLabelText('Password'), 'nana password 1');
    await user.click(screen.getByLabelText('Can read comics'));
    await user.click(screen.getByLabelText('All libraries'));
    expect(screen.getByText(/won’t see any books/)).toBeInTheDocument();
    await user.click(screen.getByLabelText('eBooks'));
    await user.click(screen.getByRole('button', { name: 'Add' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Added nana.');
    expect(bodyOf(fetchMock, 'POST', '/api/admin/users')).toEqual({
      username: 'nana',
      password: 'nana password 1',
      type: 'user',
      can_download: false,
      comics: true,
      libraries: ['lib-ebooks'],
    });
    expect(screen.getByText('nana')).toBeInTheDocument();
  });

  it('shows why an add failed', async () => {
    mockFetch({
      'GET /api/admin/users': { users: [ROBIN, KID], libraries: LIBRARIES },
      'POST /api/admin/users': () => reply(400, { detail: 'That user name is taken.' }),
    });
    renderUsers();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('User name'), 'kid');
    await user.type(screen.getByLabelText('Password'), 'kid password 9');
    await user.click(screen.getByRole('button', { name: 'Add' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('That user name is taken.');
  });

  it('changes someone and sets a new password', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/users': { users: [ROBIN, KID], libraries: LIBRARIES },
      'PATCH /api/admin/users/u-kid': (init) => reply(200, { ...KID, ...JSON.parse(init.body), password: undefined }),
    });
    renderUsers();
    const user = userEvent.setup();
    await screen.findByText('kid');
    const row = screen.getByText('kid').closest('li');
    await user.click(within(row).getByRole('button', { name: 'Change' }));
    await user.click(within(row).getByLabelText('Can save books to their phone'));
    await user.click(within(row).getByLabelText('eBooks'));
    await user.type(within(row).getByLabelText('New password for kid'), 'new kid password 2');
    await user.click(within(row).getByRole('button', { name: 'Save' }));
    expect(await within(row).findByRole('status')).toHaveTextContent('they were signed out');
    expect(bodyOf(fetchMock, 'PATCH', '/api/admin/users/u-kid')).toEqual({
      type: 'user',
      can_download: true,
      comics: false,
      libraries: ['lib-audio', 'lib-ebooks'],
      password: 'new kid password 2',
    });
    expect(within(row).getByText('2 of 2 libraries · Can save to phone')).toBeInTheDocument();
  });

  it('removes someone only after asking', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/users': { users: [ROBIN, KID], libraries: LIBRARIES },
      'DELETE /api/admin/users/u-kid': { removed: true },
    });
    renderUsers();
    const user = userEvent.setup();
    await screen.findByText('kid');
    const row = screen.getByText('kid').closest('li');
    await user.click(within(row).getByRole('button', { name: 'Change' }));
    await user.click(within(row).getByRole('button', { name: 'Remove' }));
    expect(screen.getByRole('alertdialog', { name: 'Remove kid?' })).toHaveTextContent('can’t be undone');
    expect(fetchMock.mock.calls.some(([, init = {}]) => init.method === 'DELETE')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Yes, remove' }));
    await vi.waitFor(() => expect(screen.queryByText('kid')).not.toBeInTheDocument());
  });

  it('does not offer to turn yourself off or remove yourself', async () => {
    mockFetch({ 'GET /api/admin/users': { users: [ROBIN, KID], libraries: LIBRARIES } });
    renderUsers();
    const user = userEvent.setup();
    await screen.findByText('kid');
    const row = screen.getByText('Robin').closest('li');
    await user.click(within(row).getByRole('button', { name: 'Change' }));
    expect(within(row).queryByRole('button', { name: 'Turn off' })).not.toBeInTheDocument();
    expect(within(row).queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument();
    expect(within(row).queryByLabelText('Kind of account')).not.toBeInTheDocument();
  });
});

describe('Delete my account', () => {
  const kid = { id: 2, abs_user_id: 'u-kid', username: 'kid', type: 'user', is_admin: false };

  it('needs your password, then signs you out', async () => {
    const onDeleted = vi.fn();
    const fetchMock = mockFetch({
      'GET /api/system/status': { version: '0.1.0', audiobookshelf: { reachable: true } },
      'GET /api/auth/devices': { devices: [] },
      'POST /api/me/delete': (init) =>
        JSON.parse(init.body).password === 'kid password 1'
          ? reply(200, { deleted: true })
          : reply(400, { detail: "That password isn't right." }),
    });
    render(<MemoryRouter><Account user={kid} onDeleted={onDeleted} /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Delete my account…' }));
    await user.type(screen.getByLabelText('Your password, to confirm'), 'wrong');
    await user.click(screen.getByRole('button', { name: 'Delete it for good' }));
    expect(await screen.findByRole('alert')).toHaveTextContent("That password isn't right.");
    expect(onDeleted).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText('Your password, to confirm'));
    await user.type(screen.getByLabelText('Your password, to confirm'), 'kid password 1');
    await user.click(screen.getByRole('button', { name: 'Delete it for good' }));
    await vi.waitFor(() => expect(onDeleted).toHaveBeenCalled());
    expect(bodyOf(fetchMock, 'POST', '/api/me/delete')).toBeTruthy();
  });

  it('is not offered to the root account', () => {
    mockFetch({ 'GET /api/system/status': { version: '0.1.0', audiobookshelf: { reachable: true } } });
    render(<MemoryRouter><Account user={ME} onDeleted={() => {}} /></MemoryRouter>);
    expect(screen.queryByRole('button', { name: 'Delete my account…' })).not.toBeInTheDocument();
  });
});
