import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';
import { describe as describeRule, ruleFrom } from './pages/AutoCollections.jsx';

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

const admin = { id: 1, username: 'Robin', type: 'root', is_admin: true, can_download: true, sees_comics: true };
const kid = { id: 2, username: 'kid', type: 'user', is_admin: false, can_download: false, sees_comics: false };
const card = (id, title) => ({
  id, title, author: 'Someone', cover: `/api/items/${id}/cover`, formats: ['audiobook'], progress: null,
  versions: [{ id, kind: 'book', source: 'abs' }],
});
const book = {
  id: 'b1', library_id: 'lib-audio', title: 'Project Hail Mary', subtitle: null, author: 'Andy Weir', narrator: null,
  series: null, duration: 3600, has_audio: true, ebook_format: null, cover: null, added_at: 1, progress: null,
  description: '', authors: [], narrators: [], series_list: [], chapters: [], ebook: null,
};

describe('Collections', () => {
  it('lists shared, comic and personal collections, and makes a new one', async () => {
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/collections': {
        shared: [{ id: 'col-1', name: 'Rama', count: 2, covers: ['/api/items/b2/cover'], kind: 'shared', rule: 3 }],
        mine: [],
        can_share: true,
      },
      'GET /api/comics/collections': [{ id: '5', name: 'Space Comics', count: 2, cover: '/api/comics/collections/5/cover', kind: 'comics' }],
      'POST /api/collections/mine': { id: '9' },
      'GET /api/collections/mine/9': { id: '9', name: 'Bedtime', description: '', count: 0, kind: 'mine', items: [] },
    });
    renderAt('/collections');
    expect(await screen.findByRole('link', { name: 'Rama 2 books Automatic' })).toHaveAttribute('href', '/collections/shared/col-1');
    expect(screen.getByText('Automatic')).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Space Comics 2 books' })).toHaveAttribute('href', '/collections/comics/5');
    expect(screen.getByRole('link', { name: 'Automatic collections' })).toBeInTheDocument();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('New collection'), 'Bedtime');
    await user.click(screen.getByRole('button', { name: 'Make it' }));
    expect(await screen.findByRole('heading', { name: 'Bedtime' })).toBeInTheDocument();
    const made = fetchMock.mock.calls.find(([u, i]) => u === '/api/collections/mine' && i.method === 'POST');
    expect(JSON.parse(made[1].body)).toEqual({ name: 'Bedtime' });
  });

  it('shows a collection in order and lets its owner reorder and take books out', async () => {
    let items = [card('b1', 'One'), card('b2', 'Two')];
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/collections/mine/9': () => reply(200, { id: '9', name: 'Bedtime', description: 'Night.', count: items.length, kind: 'mine', items }),
      'PATCH /api/collections/mine/9': (init) => {
        const order = JSON.parse(init.body).order.map((r) => r.id);
        items = order.map((id) => items.find((b) => b.id === id));
        return reply(200, { ok: true });
      },
      'DELETE /api/collections/mine/9/items/abs/b1': () => {
        items = items.filter((b) => b.id !== 'b1');
        return reply(200, { ok: true });
      },
    });
    renderAt('/collections/mine/9');
    expect(await screen.findByRole('heading', { name: 'Bedtime' })).toBeInTheDocument();
    expect(screen.getByText(/Only you see this/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Change' }));
    await user.click(screen.getByRole('button', { name: 'Move Two up' }));
    const list = await screen.findByRole('list', { name: 'Books in order' });
    await vi.waitFor(() => expect(within(list).getAllByRole('link').map((a) => a.textContent)).toEqual(['Two', 'One']));
    const patch = fetchMock.mock.calls.find(([u, i]) => u === '/api/collections/mine/9' && i.method === 'PATCH');
    expect(JSON.parse(patch[1].body)).toEqual({ order: [{ id: 'b2', source: 'abs' }, { id: 'b1', source: 'abs' }] });
    await user.click(screen.getByRole('button', { name: 'Take One out' }));
    await vi.waitFor(() => expect(within(list).getAllByRole('link').map((a) => a.textContent)).toEqual(['Two']));
  });

  it('adds a book to collections from its page', async () => {
    let has = false;
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/items/b1': book,
      'GET /api/items/b1/collections?source=abs': () => reply(200, { mine: [{ id: '9', name: 'Bedtime', has }] }),
      'POST /api/collections/mine/9/items': () => {
        has = true;
        return reply(200, { ok: true });
      },
    });
    renderAt('/book/b1');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Add to a collection' }));
    const panel = screen.getByRole('region', { name: 'Add to a collection' });
    await user.click(await within(panel).findByRole('checkbox', { name: 'Bedtime' }));
    expect(await within(panel).findByText('Added to Bedtime.')).toBeInTheDocument();
    expect(within(panel).getByRole('checkbox', { name: 'Bedtime' })).toBeChecked();
    expect(within(panel).queryByText(/Shared collections/)).not.toBeInTheDocument(); // not an admin
    const call = fetchMock.mock.calls.find(([u]) => u === '/api/collections/mine/9/items');
    expect(JSON.parse(call[1].body)).toEqual({ id: 'b1', source: 'abs' });
  });

  it('builds and describes automatic collection rules', () => {
    const base = { conditions: [], smartMatch: 'all', sort: 'title', desc: false, limit: '' };
    expect(ruleFrom({ ...base, kind: 'series', value: ' Rama ' })).toEqual({ value: 'Rama' });
    expect(ruleFrom({ ...base, kind: 'genre', values: 'Sci-Fi, Space,', match: 'all' })).toEqual({ values: ['Sci-Fi', 'Space'], match: 'all' });
    expect(ruleFrom({ ...base, kind: 'list', list_id: '3' })).toEqual({ list_id: 3 });
    expect(ruleFrom({ ...base, kind: 'smart', conditions: [{ field: 'year', op: 'under', value: ' 1950 ' }], limit: '10' }))
      .toEqual({ conditions: [{ field: 'year', op: 'under', value: '1950' }], match: 'all', sort: 'title', desc: false, limit: 10 });
    expect(describeRule({ kind: 'series', rule: { value: 'Rama' } })).toBe('Every book in the series Rama, in order');
    expect(describeRule({ kind: 'list', rule: { list_id: 3 } }, [{ id: 3, name: 'Trending' }]))
      .toBe('The books from Bindarr’s list Trending that the library has');
  });

  it('makes an automatic collection after showing which books it picks', async () => {
    let rules = [];
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/admin/collection-rules': () => reply(200, { rules, lists: null, lists_problem: null }),
      'POST /api/admin/collection-rules/preview': { count: 2, titles: ['Rendezvous with Rama', 'Rama II'] },
      'POST /api/admin/collection-rules': (init) => {
        const b = JSON.parse(init.body);
        rules = [{ id: 1, ...b, last_count: 2, last_run: 1765000000, last_error: null, collections: 1 }];
        return reply(200, { ...rules[0], ran: { ran: 1, problems: 0 } });
      },
    });
    renderAt('/collections/automatic');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'New automatic collection' }));
    const form = screen.getByRole('form', { name: 'New automatic collection' });
    await user.type(within(form).getByLabelText('Name'), 'Rama');
    await user.type(within(form).getByLabelText('Series name'), 'Rama');
    await user.click(within(form).getByRole('button', { name: 'See which books' }));
    expect(await within(form).findByText('Rendezvous with Rama · Rama II')).toBeInTheDocument();
    await user.click(within(form).getByRole('button', { name: 'Make it' }));
    expect(await screen.findByText('Saved: 2 books.')).toBeInTheDocument();
    expect(screen.getByText('Every book in the series Rama, in order')).toBeInTheDocument();
    const made = fetchMock.mock.calls.find(([u, i]) => u === '/api/admin/collection-rules' && i.method === 'POST');
    expect(JSON.parse(made[1].body)).toEqual({ name: 'Rama', description: '', kind: 'series', rule: { value: 'Rama' } });
  });
});
