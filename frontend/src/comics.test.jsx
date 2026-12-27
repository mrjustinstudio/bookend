import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import Comics from './pages/Comics.jsx';
import ComicSeries, { placeLabel } from './pages/ComicSeries.jsx';
import ComicReader from './pages/ComicReader.jsx';
import { READER_DEFAULTS, rightToLeft, tapZone } from './reader/settings.js';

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

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/comics" element={<Comics />} />
        <Route path="/comics/:libraryId" element={<Comics />} />
        <Route path="/comics/series/:id" element={<ComicSeries />} />
        <Route path="/comics/read/:chapterId" element={<ComicReader />} />
      </Routes>
    </MemoryRouter>,
  );
}

const saga = { id: 10, name: 'Saga', library_id: 1, pages: 66, cover: '/api/comics/series/10/cover' };
const LIBS = [
  { id: 1, name: 'Comics', manga: false },
  { id: 2, name: 'Manga', manga: true },
];

describe('the Comics tab', () => {
  it('shows the first library, sorted by name, with more on request', async () => {
    const more = { ...saga, id: 11, name: 'Sandman' };
    const fetchMock = mockFetch({
      'GET /api/comics/libraries': LIBS,
      'GET /api/comics/libraries/1/series?sort=name&page=1&size=60': { items: [saga], page: 1, pages: 2, total: 2 },
      'GET /api/comics/libraries/1/series?sort=name&page=2&size=60': { items: [more], page: 2, pages: 2, total: 2 },
      'GET /api/comics/libraries/1/series?sort=added&page=1&size=60': { items: [more], page: 1, pages: 1, total: 1 },
    });
    renderAt('/comics');
    expect(await screen.findByRole('link', { name: 'Saga' })).toHaveAttribute('href', '/comics/series/10');
    expect(screen.getByRole('link', { name: 'Manga' })).toHaveAttribute('href', '/comics/2');
    expect(screen.getByText('2 series')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Show more' }));
    expect(await screen.findByRole('link', { name: 'Sandman' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Show more' })).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Sort by'), 'added');
    expect(await screen.findByText('1 series')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => u.includes('sort=added'))).toBe(true);
  });

  it('finds comics by name', async () => {
    mockFetch({
      'GET /api/comics/libraries': LIBS,
      'GET /api/comics/libraries/1/series?sort=name&page=1&size=60': { items: [], page: 1, pages: 1, total: 0 },
      'GET /api/comics/search?q=saga': [saga],
    });
    renderAt('/comics/1');
    expect(await screen.findByText('No comics here.')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Find a comic'), 'saga');
    await user.click(screen.getByRole('button', { name: 'Find' }));
    expect(await screen.findByRole('link', { name: 'Saga' })).toBeInTheDocument();
  });

  it('says when comics need the Kavita key', async () => {
    mockFetch({
      'GET /api/comics/libraries': () =>
        reply(503, { detail: 'Comics need the Kavita key. An admin can add it in Settings, under Connections.' }),
    });
    renderAt('/comics');
    expect(await screen.findByRole('alert')).toHaveTextContent('Comics need the Kavita key.');
  });
});

const sagaDetail = {
  ...saga,
  manga: false,
  continue_id: 1002,
  chapters: [
    { id: 1001, title: '#1: The Beginning', group: null, pages: 28, place: { page: 27, pages: 28, finished: true } },
    { id: 1002, title: '#2', group: null, pages: 28, place: null },
    { id: 1003, title: 'Saga Annual', group: 'Specials', pages: 10, place: null },
  ],
};

describe('a comic series', () => {
  it('lists its issues and continues where you are', async () => {
    mockFetch({ 'GET /api/comics/series/10': sagaDetail });
    renderAt('/comics/series/10');
    expect(await screen.findByRole('heading', { name: 'Saga' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Continue: #2' })).toHaveAttribute('href', '/comics/read/1002');
    expect(screen.getByText('Read')).toBeInTheDocument();
    expect(screen.getByText('Specials')).toBeInTheDocument();
    expect(screen.getByText('3 issues')).toBeInTheDocument();
  });

  it('starts at the first issue when nothing is read', async () => {
    mockFetch({ 'GET /api/comics/series/10': { ...sagaDetail, continue_id: null } });
    renderAt('/comics/series/10');
    expect(await screen.findByRole('link', { name: 'Start reading' })).toHaveAttribute('href', '/comics/read/1001');
  });

  it('writes your place plainly', () => {
    expect(placeLabel(null)).toBeNull();
    expect(placeLabel({ page: 4, pages: 28, finished: false })).toBe('Page 5 of 28');
    expect(placeLabel({ page: 27, pages: 28, finished: true })).toBe('Read');
  });
});

const chapter = (over = {}) => ({
  id: 1002,
  series_id: 10,
  series_name: 'Saga',
  title: '#2',
  pages: 3,
  manga: false,
  previous_id: 1001,
  next_id: 1003,
  place: { page: 1, pages: 3, finished: false },
  ...over,
});

function readerRoutes(over = {}, reader = READER_DEFAULTS) {
  return mockFetch({
    'GET /api/me/settings': { reader },
    'GET /api/comics/chapters/1002': chapter(over),
    'PUT /api/comics/chapters/1002/place': (init) => reply(200, JSON.parse(init.body)),
  });
}

function tap(x) {
  const area = screen.getByTestId('comic-page');
  vi.spyOn(area, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 300, height: 400 });
  fireEvent.click(area, { clientX: x });
}

const puts = (fetchMock) =>
  fetchMock.mock.calls.filter(([, init]) => init.method === 'PUT').map(([, init]) => JSON.parse(init.body));

describe('the comic reader', () => {
  it('opens where you stopped and turns pages with taps', async () => {
    const fetchMock = readerRoutes();
    renderAt('/comics/read/1002');
    expect(await screen.findByRole('img', { name: 'Page 2' })).toHaveAttribute('src', '/api/comics/chapters/1002/pages/1');
    expect(screen.getByText('Page 2 of 3')).toBeInTheDocument();
    tap(250); // right side: forward
    expect(screen.getByRole('img', { name: 'Page 3' })).toBeInTheDocument();
    tap(20); // left side: back
    expect(screen.getByRole('img', { name: 'Page 2' })).toBeInTheDocument();
    tap(150); // middle: hide the bars
    expect(screen.queryByText('Page 2 of 3')).not.toBeInTheDocument();
    await vi.waitFor(() => expect(puts(fetchMock)).toEqual([{ page: 1 }]), { timeout: 3000 });
  });

  it('finishes the issue on the last page and offers the next one', async () => {
    const fetchMock = readerRoutes({ place: { page: 2, pages: 3, finished: false } });
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 3' });
    tap(250);
    expect(screen.getByText('You finished #2.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Next issue' })).toBeInTheDocument();
    await vi.waitFor(() => expect(puts(fetchMock)).toContainEqual({ page: 2, finished: true }));
  });

  it('reads manga right to left', async () => {
    readerRoutes({ manga: true, place: null });
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 1' });
    tap(20); // left side goes forward in manga
    expect(screen.getByRole('img', { name: 'Page 2' })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(screen.getByRole('img', { name: 'Page 1' })).toBeInTheDocument();
  });

  it('follows the page order chosen in Settings', async () => {
    readerRoutes({ manga: true, place: null }, { ...READER_DEFAULTS, comic_direction: 'ltr' });
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 1' });
    await vi.waitFor(() => {
      tap(250);
      expect(screen.getByRole('img', { name: 'Page 2' })).toBeInTheDocument();
    });
  });

  it('starts over an issue you finished', async () => {
    readerRoutes({ place: { page: 2, pages: 3, finished: true } });
    renderAt('/comics/read/1002');
    expect(await screen.findByRole('img', { name: 'Page 1' })).toBeInTheDocument();
  });
});

describe('reader helpers', () => {
  it('knows which way pages go', () => {
    expect(rightToLeft('auto', true)).toBe(true);
    expect(rightToLeft('auto', false)).toBe(false);
    expect(rightToLeft('ltr', true)).toBe(false);
    expect(rightToLeft('rtl', false)).toBe(true);
  });

  it('splits a tap into back, menu and forward', () => {
    expect(tapZone(10, 300, false)).toBe('back');
    expect(tapZone(150, 300, false)).toBe('menu');
    expect(tapZone(290, 300, false)).toBe('forward');
    expect(tapZone(10, 300, true)).toBe('forward');
    expect(tapZone(10, 0, false)).toBe('forward');
  });
});
