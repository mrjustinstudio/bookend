import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';
import { formatClock, formatDuration, plainText, progressLabel, withWidth } from './format.js';
import { ALL, itemsPath } from './pages/Library.jsx';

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

const me = { id: 1, username: 'Robin', type: 'root', is_admin: true, can_download: true };
const libs = [
  { id: 'lib-audio', name: 'Audiobooks' },
  { id: 'lib-ebooks', name: 'eBooks' },
];
const card = (id, title, extra = {}) => ({
  id,
  library_id: 'lib-audio',
  title,
  subtitle: null,
  author: 'Andy Weir',
  narrator: null,
  series: null,
  duration: 3600,
  has_audio: true,
  ebook_format: null,
  cover: `/api/items/${id}/cover?v=1`,
  added_at: 1,
  progress: null,
  ...extra,
});
const phm = card('item-phm', 'Project Hail Mary', {
  progress: { fraction: 0.25, current_time: 900, ebook_fraction: 0, finished: false, last_update: 1 },
});
const armada = card('item-armada', 'Armada', { author: 'Ernest Cline' });
const base = { 'GET /api/auth/status': { user: me }, 'GET /api/libraries': libs };

describe('Home', () => {
  it('shows the shelves of each library', async () => {
    mockFetch({
      ...base,
      'GET /api/libraries/lib-audio/shelves': [{ id: 'continue-listening', label: 'Continue Listening', items: [phm] }],
      'GET /api/libraries/lib-ebooks/shelves': [],
    });
    renderAt('/');
    expect(await screen.findByText('Continue Listening')).toBeInTheDocument();
    expect(screen.getByText('Audiobooks')).toBeInTheDocument();
    expect(screen.queryByText('eBooks')).not.toBeInTheDocument(); // nothing to show there
    const link = screen.getByRole('link', { name: 'Project Hail Mary Andy Weir' });
    expect(link).toHaveAttribute('href', '/book/item-phm');
    expect(link.querySelector('img')).toHaveAttribute('src', '/api/items/item-phm/cover?v=1&width=400');
  });

  it('shows magazines with the newest issue first, for people who see comics', async () => {
    const wired = { id: 40, name: 'Wired', library_id: 4, pages: 400, cover: '/api/comics/series/40/cover', issue_at: Date.UTC(2024, 5, 2, 12) };
    const digest = { id: 41, name: 'Annual Digest', library_id: 4, pages: 90, cover: null, issue_at: null };
    mockFetch({
      'GET /api/auth/status': { user: { ...me, sees_comics: true } },
      'GET /api/libraries': [],
      'GET /api/comics/continue': [],
      'GET /api/comics/magazines?size=20': { libraries: [{ id: 4, name: 'Magazines', manga: false, magazines: true }], latest: [wired, digest] },
    });
    renderAt('/');
    expect(await screen.findByRole('heading', { name: 'Magazines' })).toBeInTheDocument();
    const cards = screen.getAllByRole('link').filter((l) => l.getAttribute('href').startsWith('/comics/series/'));
    expect(cards.map((l) => l.querySelector('p').textContent)).toEqual(['Wired', 'Annual Digest']);
    expect(screen.getByText(/^New issue Jun 2$/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'See all' })).toHaveAttribute('href', '/comics/4');
  });

  it('has no magazines shelf without a magazines library', async () => {
    mockFetch({
      'GET /api/auth/status': { user: { ...me, sees_comics: true } },
      'GET /api/libraries': libs,
      'GET /api/libraries/lib-audio/shelves': [{ id: 'continue-listening', label: 'Continue Listening', items: [phm] }],
      'GET /api/libraries/lib-ebooks/shelves': [],
      'GET /api/comics/magazines?size=20': { libraries: [], latest: [] },
    });
    renderAt('/');
    expect(await screen.findByText('Continue Listening')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Magazines' })).not.toBeInTheDocument();
  });
});

describe('Library', () => {
  it('opens on All: one card per book, with icons for the kinds the library has', async () => {
    const both = {
      ...phm,
      key: 'project hail mary|weir',
      formats: ['audiobook', 'ebook'],
      versions: [{ id: 'item-phm', kind: 'book', source: 'abs' }, { id: 'item-phm-ebook', kind: 'book', source: 'abs' }],
    };
    const saga = { ...card('7', 'Saga'), source: 'kavita', kind: 'comic', author: null, formats: ['comic'], cover: '/api/comics/series/7/cover' };
    const fetchMock = mockFetch({
      ...base,
      [`GET /api${itemsPath(ALL, { page: 0, order: 'title', show: 'all' })}`]: { total: 2, page: 0, limit: 48, items: [both, saga] },
    });
    renderAt('/library');
    const link = await screen.findByRole('link', { name: 'Project Hail Mary (Audiobook, Ebook) Andy Weir' });
    expect(link).toHaveAttribute('href', '/book/item-phm');
    expect(link.querySelectorAll('[data-testid="formats"] svg')).toHaveLength(2);
    expect(screen.getByRole('link', { name: 'Saga (Comic)' })).toHaveAttribute('href', '/comics/series/7');
    expect(screen.getByRole('link', { name: 'All' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Audiobooks' })).toHaveAttribute('href', '/library/lib-audio');
    expect(fetchMock.mock.calls.map(([u]) => u)).toContain('/api/all?page=0&limit=48&sort=title&desc=false&show=all');
  });

  it('opens a library tab, lists books and shows more', async () => {
    const first = itemsPath('lib-audio', { page: 0, order: 'title', show: 'all' });
    const second = itemsPath('lib-audio', { page: 1, order: 'title', show: 'all' });
    mockFetch({
      ...base,
      [`GET /api${first}`]: { total: 2, page: 0, limit: 48, items: [armada] },
      [`GET /api${second}`]: { total: 2, page: 1, limit: 48, items: [phm] },
    });
    renderAt('/library/lib-audio');
    expect(await screen.findByRole('link', { name: 'Armada Ernest Cline' })).toBeInTheDocument();
    expect(screen.getByText('2 books')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Show more' }));
    expect(await screen.findByRole('link', { name: 'Project Hail Mary Andy Weir' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Show more' })).not.toBeInTheDocument();
  });

  it('sorts and filters through the server', async () => {
    const fetchMock = mockFetch({
      ...base,
      [`GET /api${itemsPath('lib-ebooks', { page: 0, order: 'title', show: 'all' })}`]: { total: 1, page: 0, limit: 48, items: [armada] },
      [`GET /api${itemsPath('lib-ebooks', { page: 0, order: 'added', show: 'all' })}`]: { total: 1, page: 0, limit: 48, items: [armada] },
      [`GET /api${itemsPath('lib-ebooks', { page: 0, order: 'added', show: 'finished' })}`]: { total: 0, page: 0, limit: 48, items: [] },
    });
    renderAt('/library/lib-ebooks');
    await screen.findByRole('link', { name: 'Armada Ernest Cline' });
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Sort by'), 'added');
    await user.selectOptions(screen.getByLabelText('Show'), 'finished');
    expect(await screen.findByText('No books here.')).toBeInTheDocument();
    const urls = fetchMock.mock.calls.map(([u]) => u);
    expect(urls).toContain('/api/libraries/lib-ebooks/items?page=0&limit=48&sort=added&desc=true&show=finished');
  });
});

describe('Book page', () => {
  const detail = {
    ...phm,
    description: '<p>A lone <b>astronaut</b>.</p><p>Science!</p>',
    published_year: '2021',
    authors: [{ id: 'author-weir', name: 'Andy Weir' }],
    narrators: ['Ray Porter'],
    series_list: [{ id: 'series-x', name: 'Standalone', sequence: '1' }],
    chapters: [
      { title: 'Chapter 1', start: 0, end: 600 },
      { title: 'Chapter 2', start: 3725, end: 7200 },
    ],
    ebook: null,
  };

  it('shows the book and marks it finished', async () => {
    const fetchMock = mockFetch({
      ...base,
      'GET /api/items/item-phm': detail,
      'POST /api/items/item-phm/finished': () =>
        reply(200, { progress: { fraction: 1, current_time: 0, ebook_fraction: 0, finished: true, last_update: 2 } }),
    });
    renderAt('/book/item-phm');
    expect(await screen.findByRole('heading', { name: 'Project Hail Mary' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Andy Weir' })).toHaveAttribute('href', '/author/author-weir');
    expect(screen.getByRole('link', { name: 'Standalone #1' })).toHaveAttribute('href', '/series/lib-audio/series-x');
    expect(screen.getByText('Ray Porter')).toBeInTheDocument();
    expect(screen.getByText('Audiobook, 1 h · 2021')).toBeInTheDocument();
    expect(screen.getByText('25% listened')).toBeInTheDocument();
    expect(screen.getByText(/A lone astronaut\./)).toBeInTheDocument();
    expect(screen.queryByText(/<b>/)).not.toBeInTheDocument();
    expect(screen.getByText('Chapters (2)')).toBeInTheDocument();
    expect(screen.getByText('1:02:05')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Mark finished' }));
    expect(await screen.findByRole('button', { name: 'Mark not finished' })).toBeInTheDocument();
    expect(screen.getByText('Finished')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u, i]) => u === '/api/items/item-phm/finished' && i.method === 'POST');
    expect(JSON.parse(call[1].body)).toEqual({ finished: true });
  });

  it('fills the page: Details, the chapter you are in, a long description and more books', async () => {
    const words = `${'A lone astronaut wakes up far from home. '.repeat(14)}The end.`;
    mockFetch({
      ...base,
      'GET /api/items/item-phm': {
        ...detail,
        description: words,
        published_date: '2021-05-04',
        publisher: 'Ballantine',
        language: 'English',
        genres: ['Science Fiction', 'Thriller'],
        tags: [],
        isbn: null,
        size: 3_460_300,
        added_at: Date.UTC(2026, 11, 2, 12),
      },
      'GET /api/items/item-phm/related': [
        { kind: 'author', id: 'author-weir', label: 'More by Andy Weir', items: [card('item-artemis', 'Artemis')] },
      ],
    });
    renderAt('/book/item-phm');
    await screen.findByRole('heading', { name: 'Project Hail Mary' });
    // Details: only what's known, nothing named twice on the page.
    const details = screen.getByRole('heading', { name: 'Details' }).parentElement;
    const rows = [...details.querySelectorAll('dt')].map((dt) => [dt.textContent, dt.nextSibling.textContent]);
    expect(rows).toEqual([
      ['Published', 'May 4, 2021'],
      ['Publisher', 'Ballantine'],
      ['Language', 'English'],
      ['Genres', 'Science Fiction, Thriller'],
      ['Length', '1 h'],
      ['Size', '3.5 MB'],
      ['Added', 'December 2, 2026'],
    ]);
    // The chapter being listened to.
    expect(screen.getByText(/now in Chapter 1/)).toBeInTheDocument();
    expect(screen.getByText("You're here").closest('li')).toHaveAttribute('aria-current', 'true');
    // A long description opens with More.
    const more = screen.getByRole('button', { name: 'More' });
    expect(screen.getByText(/The end\./)).toHaveClass('line-clamp-6');
    await userEvent.setup().click(more);
    expect(screen.getByText(/The end\./)).not.toHaveClass('line-clamp-6');
    expect(screen.getByRole('button', { name: 'Less' })).toHaveAttribute('aria-expanded', 'true');
    // More by the author.
    expect(await screen.findByRole('heading', { name: 'More by Andy Weir' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Artemis Andy Weir' })).toHaveAttribute('href', '/book/item-artemis');
  });

  it('works without the rows of more books', async () => {
    mockFetch({ ...base, 'GET /api/items/item-phm': { ...detail, description: 'Short.' } });
    renderAt('/book/item-phm');
    expect(await screen.findByText('Short.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'More' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /^More by/ })).not.toBeInTheDocument();
  });

  it('says where a description from elsewhere came from', async () => {
    mockFetch({ ...base, 'GET /api/items/item-phm': { ...detail, description: 'Found words.', description_source: 'Open Library' } });
    renderAt('/book/item-phm');
    expect(await screen.findByText('Found words.')).toBeInTheDocument();
    expect(screen.getByText('Description from Open Library')).toBeInTheDocument();
  });

  it('lists the copies of a book and remembers the one picked', async () => {
    const versions = [
      { id: 'item-phm', has_audio: true, duration: 3600, ebook_format: null, library: 'Audiobooks', language: null, chosen: false },
      { id: 'item-phm-ebook', has_audio: false, duration: 0, ebook_format: 'epub', library: 'eBooks', language: 'English', chosen: false },
    ];
    const fetchMock = mockFetch({
      ...base,
      'GET /api/items/item-phm': detail,
      'GET /api/items/item-phm/versions': { key: 'project hail mary|weir', versions },
      'GET /api/items/item-phm-ebook': { ...detail, id: 'item-phm-ebook', has_audio: false, ebook: { format: 'epub', readable: true } },
      'GET /api/items/item-phm-ebook/versions': { key: 'project hail mary|weir', versions: versions.map((v) => ({ ...v, chosen: v.id === 'item-phm-ebook' })) },
      'PUT /api/items/item-phm-ebook/version': { key: 'project hail mary|weir', versions },
    });
    renderAt('/book/item-phm');
    const here = await screen.findByRole('radio', { name: 'Audiobook, 1 h · Audiobooks' });
    expect(here).toBeChecked();
    const user = userEvent.setup();
    await user.click(screen.getByRole('radio', { name: 'Ebook (EPUB) · eBooks · English' }));
    expect(await screen.findByRole('link', { name: 'Read' })).toHaveAttribute('href', '/read/item-phm-ebook');
    expect(screen.getByRole('radio', { name: /Ebook \(EPUB\)/ })).toBeChecked();
    expect(screen.getByText('Your pick')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u, i]) => u === '/api/items/item-phm-ebook/version' && i.method === 'PUT')).toBe(true);
  });

  it('says when the book is not there', async () => {
    mockFetch({ ...base, 'GET /api/items/gone': () => reply(404, { detail: 'Not found in Audiobookshelf.' }) });
    renderAt('/book/gone');
    expect(await screen.findByRole('alert')).toHaveTextContent('Not found in Audiobookshelf.');
  });
});

describe('Search', () => {
  it('looks in every library and puts the answers together', async () => {
    mockFetch({
      ...base,
      'GET /api/libraries/lib-audio/search?q=rama': { books: [armada], series: [], authors: [{ id: 'a1', name: 'Arthur C. Clarke' }] },
      'GET /api/libraries/lib-ebooks/search?q=rama': {
        books: [card('item-rama', 'Rendezvous with Rama'), armada],
        series: [{ id: 's1', name: 'Rama' }],
        authors: [{ id: 'a1', name: 'Arthur C. Clarke' }],
      },
    });
    renderAt('/search');
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Search'), 'rama');
    await user.click(screen.getByRole('button', { name: 'Search' }));
    expect(await screen.findByRole('link', { name: 'Rendezvous with Rama Andy Weir' })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Armada Ernest Cline' })).toHaveLength(1);
    expect(screen.getAllByRole('link', { name: 'Arthur C. Clarke' })).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Rama' })).toHaveAttribute('href', '/series/lib-ebooks/s1');
  });
});

describe('format', () => {
  it('writes lengths, clock times and progress', () => {
    expect(formatDuration(42780)).toBe('11 h 53 min');
    expect(formatDuration(7200)).toBe('2 h');
    expect(formatDuration(1500)).toBe('25 min');
    expect(formatClock(59)).toBe('0:59');
    expect(formatClock(3725)).toBe('1:02:05');
    expect(progressLabel({ progress: { fraction: 0, ebook_fraction: 0.4, finished: false } })).toBe('40% read');
    expect(progressLabel({ progress: null })).toBeNull();
    expect(plainText('a<br>b &amp; c')).toBe('a\nb & c');
    expect(plainText('<p>One</p><p>Two <b>bold</b></p>')).toBe('One\n\nTwo bold');
    expect(plainText('a<BR/>b< br >c')).toBe('a\nb\nc');
    // Turned back once only: written-out entities stay written out.
    expect(plainText('Fish &amp;lt;3 &amp;amp; chips')).toBe('Fish &lt;3 &amp; chips');
    expect(plainText('&lt;i&gt;not a tag&lt;/i&gt;')).toBe('<i>not a tag</i>');
    // No tag comes out of what's left after a tag is dropped.
    expect(plainText('<scr<script>ipt>alert(1)')).toBe('ipt>alert(1)');
    expect(plainText('1 < 2')).toBe('1 < 2');
    expect(plainText(null)).toBe('');
    expect(withWidth('/x?v=1', 400)).toBe('/x?v=1&width=400');
    expect(withWidth('/x', 400)).toBe('/x?width=400');
  });
});
