import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';
import { seriesList } from './components/FixBook.jsx';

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
  progress: null, description: 'A lone astronaut.', authors: [{ id: 'a', name: 'Andy Weir' }], narrators: ['Ray Porter'],
  series_list: [], chapters: [], ebook: null, genres: ['Science Fiction'], tags: [], published_year: '2021',
};
const found = {
  title: 'Project Hail Mary', author: 'Andy Weir',
  results: [{ token: 'a'.repeat(32), picture: `/api/covers/found/${'a'.repeat(32)}`, from: 'covers.openlibrary.org' }],
};

describe('Fix this book', () => {
  it('is for admins only', async () => {
    mockFetch({ 'GET /api/auth/status': { user: kid }, 'GET /api/items/item-phm': book });
    renderAt('/book/item-phm');
    await screen.findByRole('heading', { name: 'Project Hail Mary' });
    expect(screen.queryByRole('button', { name: 'Fix this book' })).not.toBeInTheDocument();
  });

  it('searches covers and saves the one picked, opened from a report', async () => {
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/items/item-phm': book,
      'GET /api/items/item-phm/covers?provider=best&title=Project+Hail+Mary&author=Andy+Weir': found,
      'POST /api/items/item-phm/cover': { ok: true },
    });
    renderAt('/book/item-phm?fix=1');
    const panel = await screen.findByRole('region', { name: 'Fix this book' });
    const user = userEvent.setup();
    await user.click(within(panel).getByRole('button', { name: 'Search' }));
    const pick = await within(panel).findByRole('button', { name: 'Use cover 1 from covers.openlibrary.org' });
    expect(pick.querySelector('img')).toHaveAttribute('src', found.results[0].picture);
    await user.click(pick);
    expect(await within(panel).findByText('Cover saved.')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u, i]) => u === '/api/items/item-phm/cover' && i.method === 'POST');
    expect(JSON.parse(call[1].body)).toEqual({ found: 'a'.repeat(32) });
  });

  it('uploads a picture as it is', async () => {
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/items/item-phm': book,
      'POST /api/items/item-phm/cover/upload': { ok: true },
    });
    renderAt('/book/item-phm?fix=1');
    const panel = await screen.findByRole('region', { name: 'Fix this book' });
    const picture = new File([new Uint8Array([137, 80, 78, 71])], 'cover.png', { type: 'image/png' });
    await userEvent.setup().upload(within(panel).getByLabelText('Upload a picture'), picture);
    expect(await within(panel).findByText('Cover saved.')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u]) => u === '/api/items/item-phm/cover/upload');
    expect(call[1].headers['Content-Type']).toBe('image/png');
    expect(call[1].body).toBe(picture);
  });

  it('corrects the details', async () => {
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: admin },
      'GET /api/items/item-phm': book,
      'PATCH /api/items/item-phm/details': { ok: true },
    });
    renderAt('/book/item-phm');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Fix this book' }));
    await user.click(screen.getByRole('tab', { name: 'Details' }));
    const form = screen.getByRole('form', { name: 'Book details' });
    const series = within(form).getByLabelText('Series and number ("Rama #2")');
    await user.type(series, 'Standalone #1');
    await user.click(within(form).getByRole('button', { name: 'Save details' }));
    expect(await screen.findByText('Details saved.')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u, i]) => u === '/api/items/item-phm/details' && i.method === 'PATCH');
    const sent = JSON.parse(call[1].body);
    expect(sent.authors).toEqual(['Andy Weir']);
    expect(sent.series).toEqual([{ name: 'Standalone', sequence: '1' }]);
    expect(sent.genres).toEqual(['Science Fiction']);
  });

  it('reads series numbers', () => {
    expect(seriesList('Rama #2, The Expanse # 4.5, Loose')).toEqual([
      { name: 'Rama', sequence: '2' },
      { name: 'The Expanse', sequence: '4.5' },
      { name: 'Loose', sequence: null },
    ]);
  });
});
