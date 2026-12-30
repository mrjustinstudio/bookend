import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';
import { browsePath, detailParts } from './format.js';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}
function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const handler = routes[`${init.method || 'GET'} ${url}`];
    if (!handler) return reply(404, { detail: `no mock for ${url}` });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const kid = { id: 2, username: 'kid', type: 'user', is_admin: false, can_download: false, sees_comics: false };
const book = {
  id: 'b1', library_id: 'lib-audio', title: 'Project Hail Mary', subtitle: null, author: 'Andy Weir', narrator: null,
  series: null, duration: 3600, has_audio: true, ebook_format: null, cover: null, added_at: 1, progress: null,
  description: '', authors: [{ id: 'a1', name: 'Andy Weir' }], narrators: ['Ray Porter'], series_list: [], chapters: [],
  ebook: null, publisher: 'Ballantine', genres: ['Science Fiction', 'Space'], tags: [], language: 'English',
  published_year: '2021', isbn: '9780593135204',
};
const card = (id, title) => ({ id, title, author: 'Someone', cover: null, formats: ['audiobook'], progress: null,
  versions: [{ id, kind: 'book', source: 'abs' }] });

describe('details you can open', () => {
  it('splits details into parts that open a list', () => {
    const parts = Object.fromEntries(detailParts(book));
    expect(parts.Genres).toEqual([
      { text: 'Science Fiction', field: 'genre', value: 'Science Fiction' },
      { text: 'Space', field: 'genre', value: 'Space' },
    ]);
    expect(parts.Published).toEqual([{ text: '2021', field: 'year', value: '2021' }]);
    expect(parts.ISBN).toEqual([{ text: '9780593135204' }]);
    expect(browsePath('publisher', 'Tor & Forge')).toBe('/browse?field=publisher&value=Tor+%26+Forge');
  });

  it('opens every book from the same publisher, and sorts them', async () => {
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/items/b1': book,
      'GET /api/items/b1/related': { rows: [] },
      'GET /api/items/b1/versions': { versions: [] },
      'GET /api/browse?field=publisher&value=Ballantine&page=0&limit=48':
        { field: 'publisher', value: 'Ballantine', label: 'Publisher', total: 2, page: 0, limit: 48,
          items: [card('b1', 'Project Hail Mary'), card('b2', 'Artemis')] },
      'GET /api/browse?field=publisher&value=Ballantine&page=0&limit=48&sort=title&desc=false':
        { field: 'publisher', value: 'Ballantine', label: 'Publisher', total: 2, page: 0, limit: 48,
          items: [card('b2', 'Artemis'), card('b1', 'Project Hail Mary')] },
    });
    render(<MemoryRouter initialEntries={['/book/b1']}><App /></MemoryRouter>);
    expect(await screen.findByRole('link', { name: 'Ray Porter' })).toHaveAttribute('href', '/browse?field=narrator&value=Ray+Porter');
    const user = userEvent.setup();
    await user.click(screen.getByRole('link', { name: 'Ballantine' }));
    expect(await screen.findByRole('heading', { name: 'Ballantine' })).toBeInTheDocument();
    expect(await screen.findByText('2 books')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('In order of'), 'title');
    const order = () => screen.getAllByRole('link').map((a) => a.getAttribute('href')).filter((h) => h.startsWith('/book/'));
    await vi.waitFor(() => expect(order()).toEqual(['/book/b2', '/book/b1']));
    expect(fetchMock.mock.calls.some(([u]) => u.includes('sort=title'))).toBe(true);
  });
});
