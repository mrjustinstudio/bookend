import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { pickMore } from './testMenu.js';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';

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

const renderAt = (path) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

const admin = { id: 1, username: 'Robin', type: 'root', is_admin: true, can_download: true };
const kid = { id: 2, username: 'kid', type: 'user', is_admin: false, can_download: false };
const book = {
  id: 'item-phm', library_id: 'lib-audio', title: 'Project Hail Mary', subtitle: null, author: 'Andy Weir',
  narrator: null, series: null, duration: 3600, has_audio: true, ebook_format: null, cover: null, added_at: 1,
  progress: null, description: '', authors: [], narrators: [], series_list: [], chapters: [], ebook: null,
};
const report = {
  id: 5, item_id: 'item-phm', title: 'Project Hail Mary', kind: 'wrong_cover', kind_label: 'Wrong cover',
  note: 'Another book.', status: 'open', created_at: 1765000000, updated_at: 1765000000, who: 'kid',
};

describe('Report a problem', () => {
  it('sends a report from the book page and shows where it stands', async () => {
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/items/item-phm': book,
      'GET /api/items/item-phm/reports': [],
      'POST /api/items/item-phm/reports': (init) => reply(200, { ...report, note: JSON.parse(init.body).note }),
    });
    renderAt('/book/item-phm');
    const user = userEvent.setup();
    await pickMore('Report a problem', user);
    const form = screen.getByRole('form', { name: 'Report a problem' });
    await user.click(within(form).getByRole('button', { name: 'Send' }));
    expect(within(form).getByRole('alert')).toHaveTextContent('Pick what is wrong first.');
    await user.click(within(form).getByRole('radio', { name: 'Wrong cover' }));
    await user.type(within(form).getByRole('textbox'), 'Another book.');
    await user.click(within(form).getByRole('button', { name: 'Send' }));
    expect(await within(form).findByText('Sent. An admin will look at it.')).toBeInTheDocument();
    expect(within(form).getByText('Reported, waiting for an admin')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u, i]) => u === '/api/items/item-phm/reports' && i.method === 'POST');
    expect(JSON.parse(call[1].body)).toEqual({ kind: 'wrong_cover', note: 'Another book.' });
    expect(screen.queryByRole('link', { name: /Problems/ })).not.toBeInTheDocument(); // not an admin
  });

  it('has a page of its own for the phone app', async () => {
    mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/items/item-phm': book,
      'GET /api/items/item-phm/reports': [{ ...report, status: 'fixed' }],
    });
    renderAt('/report/item-phm');
    expect(await screen.findByRole('heading', { name: 'Report a problem: Project Hail Mary' })).toBeInTheDocument();
    expect(await screen.findByText('Fixed')).toBeInTheDocument();
  });
});

describe('Problems page', () => {
  it('lists open reports for admins, with the count in the menu, and closes them', async () => {
    let open = 1;
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/libraries': [],
      'GET /api/admin/reports/count': () => reply(200, { open }),
      'GET /api/admin/reports?show=open': () => reply(200, { open, items: open ? [report] : [] }),
      'PATCH /api/admin/reports/5': () => {
        open = 0;
        return reply(200, { ...report, status: 'fixed' });
      },
    });
    renderAt('/problems');
    expect(await screen.findByRole('heading', { name: 'Problems' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Project Hail Mary' })).toHaveAttribute('href', '/book/item-phm');
    expect(screen.getByText('Another book.')).toBeInTheDocument();
    const nav = screen.getAllByRole('link', { name: /^Problems/ })[0];
    expect(nav).toHaveAttribute('href', '/problems');
    expect(await within(nav).findByText('1')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Fix' })).toHaveAttribute('href', '/book/item-phm?fix=1');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Mark fixed' }));
    expect(await screen.findByText('No problems reported.')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u, i]) => u === '/api/admin/reports/5' && i.method === 'PATCH'
      && JSON.parse(i.body).status === 'fixed')).toBe(true);
  });

  it('opens from the old Reports address', async () => {
    mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/libraries': [],
      'GET /api/admin/reports/count': { open: 0 },
      'GET /api/admin/reports?show=open': { open: 0, items: [] },
    });
    renderAt('/reports');
    expect(await screen.findByRole('heading', { name: 'Problems' })).toBeInTheDocument();
  });
});
