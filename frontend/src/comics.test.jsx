import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import Comics, { issueDate } from './pages/Comics.jsx';
import ComicSeries, { placeLabel } from './pages/ComicSeries.jsx';
import ComicReader from './pages/ComicReader.jsx';
import { READER_DEFAULTS, rightToLeft, tapZone } from './reader/settings.js';
import { clampZoom, NO_ZOOM, showTwo, spreadIndexOf, spreadsFor, zoomAt } from './reader/spreads.js';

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

  it('opens a magazines library on the newest issue first', async () => {
    const fetchMock = mockFetch({
      'GET /api/comics/libraries': [...LIBS, { id: 3, name: 'Magazines', manga: false, magazines: true }],
      'GET /api/comics/libraries/3/series?sort=issue&page=1&size=60': { items: [], page: 1, pages: 1, total: 0 },
    });
    renderAt('/comics/3');
    expect(await screen.findByText('No magazines here.')).toBeInTheDocument();
    expect(screen.getByLabelText('Sort by')).toHaveValue('issue');
    expect(fetchMock.mock.calls.some(([u]) => u.includes('/libraries/3/series?sort=issue'))).toBe(true);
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

  it('finds comics as you type, once typing pauses', async () => {
    const fetchMock = mockFetch({
      'GET /api/comics/libraries': LIBS,
      'GET /api/comics/libraries/1/series?sort=name&page=1&size=60': { items: [], page: 1, pages: 1, total: 0 },
      'GET /api/comics/search?q=saga': [saga],
    });
    renderAt('/comics/1');
    expect(await screen.findByText('No comics here.')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Find a comic'), 'saga');
    expect(await screen.findByRole('link', { name: 'Saga' })).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([u]) => u.includes('/comics/search')).length).toBe(1);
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
    expect(screen.getByText('Finished')).toBeInTheDocument();
    expect(screen.getByText('Specials')).toBeInTheDocument();
    expect(screen.getByText('3 issues')).toBeInTheDocument();
  });

  it('starts at the first issue when nothing is read', async () => {
    mockFetch({ 'GET /api/comics/series/10': { ...sagaDetail, continue_id: null } });
    renderAt('/comics/series/10');
    expect(await screen.findByRole('link', { name: 'Start reading' })).toHaveAttribute('href', '/comics/read/1001');
  });

  it('keeps a page order for this series', async () => {
    const fetchMock = mockFetch({
      'GET /api/comics/series/10': { ...sagaDetail, manga: true, manga_from: 'tags', direction: 'auto' },
      'PUT /api/comics/series/10/direction': (init) => reply(200, { series_id: 10, ...JSON.parse(init.body) }),
    });
    renderAt('/comics/series/10');
    const order = await screen.findByLabelText('Page order');
    expect(screen.getByText('3 issues · Manga')).toBeInTheDocument();
    expect(order).toHaveValue('auto');
    expect(screen.getByRole('option', { name: 'My setting (Auto: right to left for manga)' })).toBeInTheDocument();
    const user = userEvent.setup();
    await user.selectOptions(order, 'ltr');
    await vi.waitFor(() => expect(puts(fetchMock)).toEqual([{ direction: 'ltr' }]));
    expect(order).toHaveValue('ltr');
  });

  it('puts the page order back when it is not saved', async () => {
    mockFetch({
      'GET /api/comics/series/10': { ...sagaDetail, direction: 'rtl' },
      'PUT /api/comics/series/10/direction': () => reply(502, { detail: "Can't reach Kavita." }),
    });
    renderAt('/comics/series/10');
    const order = await screen.findByLabelText('Page order');
    await userEvent.setup().selectOptions(order, 'auto');
    expect(await screen.findByRole('alert')).toHaveTextContent("Can't reach Kavita.");
    expect(order).toHaveValue('rtl');
    expect(screen.getByRole('heading', { name: 'Saga' })).toBeInTheDocument();
  });

  it('has no page order for a reading order', async () => {
    mockFetch({ 'GET /api/comics/series/10': { ...sagaDetail, order: true } });
    renderAt('/comics/series/10');
    await screen.findByRole('heading', { name: 'Saga' });
    expect(screen.queryByLabelText('Page order')).not.toBeInTheDocument();
  });

  it('lists a magazine newest issue first, with dates', async () => {
    mockFetch({
      'GET /api/comics/series/40': {
        id: 40, name: 'Wired', cover: null, magazine: true, manga: false, direction: 'auto', continue_id: null,
        chapters: [
          { id: 4004, title: 'Issue 4: The AI issue', date: '2024-06-01', group: null, pages: 100, place: null },
          { id: 4001, title: 'Issue 1', date: '2024-05-15', group: null, pages: 100, place: null },
          { id: 4003, title: 'Issue 3', date: null, group: null, pages: 100, place: null },
        ],
      },
    });
    renderAt('/comics/series/40');
    expect(await screen.findByText('3 issues · Magazine, newest issue first')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Start reading' })).toHaveAttribute('href', '/comics/read/4004');
    const rows = screen.getAllByRole('listitem').map((li) => li.textContent);
    expect(rows).toEqual(['Issue 4: The AI issue · June 2024100 pages', 'Issue 1 · May 15, 2024100 pages', 'Issue 3100 pages']);
  });

  it('writes your place plainly', () => {
    expect(placeLabel(null)).toBeNull();
    expect(placeLabel({ page: 4, pages: 28, finished: false })).toBe('Page 5 of 28');
    expect(placeLabel({ page: 27, pages: 28, finished: true })).toBe('Finished');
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

// One page at a time unless a test says otherwise (the test window is wide).
const ONE = { ...READER_DEFAULTS, comic_spread: 'single' };

function readerRoutes(over = {}, reader = ONE) {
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
    tap(150); // middle: hide the bars (after a moment, in case it's a double tap)
    await vi.waitFor(() => expect(screen.queryByText('Page 2 of 3')).not.toBeInTheDocument());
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
    readerRoutes({ manga: true, place: null }, { ...ONE, comic_direction: 'ltr' });
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 1' });
    await vi.waitFor(() => {
      tap(250);
      expect(screen.getByRole('img', { name: 'Page 2' })).toBeInTheDocument();
    });
  });

  it('follows the series page order over the setting, and changes it from the panel', async () => {
    const fetchMock = readerRoutes({ manga: false, direction: 'rtl', place: null });
    fetchMock.mockImplementation((url, init = {}) => {
      if (url === '/api/comics/series/10/direction') return reply(200, { series_id: 10, ...JSON.parse(init.body) });
      if (url === '/api/me/settings') return reply(200, { reader: ONE });
      if (url === '/api/comics/chapters/1002') return reply(200, chapter({ manga: false, direction: 'rtl', place: null }));
      return reply(200, init.body ? JSON.parse(init.body) : {});
    });
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 1' });
    tap(20); // right to left for this series: the left side goes forward
    expect(screen.getByRole('img', { name: 'Page 2' })).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Reading settings' }));
    const group = screen.getByRole('radiogroup', { name: 'This series' });
    expect(group.querySelector('[aria-checked="true"]')).toHaveTextContent('Right to left');
    await user.click(screen.getByRole('radio', { name: 'My setting' }));
    await vi.waitFor(() =>
      expect(fetchMock.mock.calls.some(([u, i]) => u === '/api/comics/series/10/direction' && i.method === 'PUT'
        && JSON.parse(i.body).direction === 'auto')).toBe(true));
    await user.keyboard('{Escape}');
    tap(250); // back to the setting (Auto, not manga): the right side goes forward
    expect(screen.getByRole('img', { name: 'Page 3' })).toBeInTheDocument();
  });

  it('starts over an issue you finished', async () => {
    readerRoutes({ place: { page: 2, pages: 3, finished: true } });
    renderAt('/comics/read/1002');
    expect(await screen.findByRole('img', { name: 'Page 1' })).toBeInTheDocument();
  });
});

describe('two pages at a time', () => {
  const five = { pages: 5, place: null };
  const imgs = () => screen.getAllByRole('img').map((i) => i.getAttribute('alt'));

  it('shows the cover alone, then pages in pairs, on a wide screen', async () => {
    const fetchMock = readerRoutes(five, READER_DEFAULTS);
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 1' });
    expect(screen.getByText('Page 1 of 5')).toBeInTheDocument();
    tap(250);
    expect(imgs()).toEqual(['Page 2', 'Page 3']);
    expect(screen.getByText('Pages 2–3 of 5')).toBeInTheDocument();
    tap(250);
    expect(imgs()).toEqual(['Page 4', 'Page 5']);
    tap(20);
    expect(imgs()).toEqual(['Page 2', 'Page 3']);
    tap(250);
    tap(250);
    expect(screen.getByText('You finished #2.')).toBeInTheDocument();
    await vi.waitFor(() => expect(puts(fetchMock)).toContainEqual({ page: 4, finished: true }));
  });

  it('puts the first page on the right in manga', async () => {
    readerRoutes({ ...five, manga: true }, READER_DEFAULTS);
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 1' });
    tap(20); // forward in manga
    expect(imgs()).toEqual(['Page 3', 'Page 2']);
  });

  it('shows a wide page alone', async () => {
    readerRoutes({ pages: 5, place: { page: 1, pages: 5, finished: false } }, READER_DEFAULTS);
    renderAt('/comics/read/1002');
    const third = await screen.findByRole('img', { name: 'Page 3' });
    expect(imgs()).toEqual(['Page 2', 'Page 3']);
    Object.defineProperty(third, 'naturalWidth', { value: 2000 });
    Object.defineProperty(third, 'naturalHeight', { value: 1500 });
    fireEvent.load(third);
    expect(imgs()).toEqual(['Page 2']);
    tap(250);
    expect(imgs()).toEqual(['Page 3']);
    tap(250);
    expect(imgs()).toEqual(['Page 4', 'Page 5']);
  });

  it('shows one page when the screen is upright, or when asked', async () => {
    const { innerWidth, innerHeight } = window;
    try {
      window.innerWidth = 400;
      window.innerHeight = 800;
      readerRoutes(five, READER_DEFAULTS);
      renderAt('/comics/read/1002');
      await screen.findByRole('img', { name: 'Page 1' });
      tap(250);
      expect(imgs()).toEqual(['Page 2']);
      window.innerWidth = 1200;
      window.innerHeight = 700;
      fireEvent(window, new Event('resize'));
      expect(imgs()).toEqual(['Page 2', 'Page 3']);
    } finally {
      window.innerWidth = innerWidth;
      window.innerHeight = innerHeight;
    }
  });

  it('always shows two when asked, even upright', async () => {
    const { innerWidth, innerHeight } = window;
    try {
      window.innerWidth = 400;
      window.innerHeight = 800;
      readerRoutes({ pages: 5, place: { page: 1, pages: 5, finished: false } }, { ...READER_DEFAULTS, comic_spread: 'double' });
      renderAt('/comics/read/1002');
      await screen.findByRole('img', { name: 'Page 2' });
      expect(imgs()).toEqual(['Page 2', 'Page 3']);
    } finally {
      window.innerWidth = innerWidth;
      window.innerHeight = innerHeight;
    }
  });
});

describe('zooming into a comic page', () => {
  const zoomBox = () => screen.getByTestId('comic-zoom');
  // The test browser leaves ctrlKey off wheel events, so build one.
  const wheel = (el, props) => {
    const e = new Event('wheel', { bubbles: true, cancelable: true });
    Object.entries(props).forEach(([k, v]) => Object.defineProperty(e, k, { value: v }));
    fireEvent(el, e);
    return e;
  };

  it('zooms in with a double tap in the middle, and out with the button or another double tap', async () => {
    readerRoutes();
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 2' });
    tap(150);
    tap(150);
    expect(zoomBox().style.transform).toContain('scale(2)');
    expect(screen.getByText('Page 2 of 3')).toBeInTheDocument(); // the bars stay
    tap(250); // zoomed in, a tap doesn't turn the page
    expect(screen.getByRole('img', { name: 'Page 2' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Zoom out' }));
    expect(zoomBox().style.transform).toBe('');
    tap(150);
    tap(150);
    expect(zoomBox().style.transform).toContain('scale(2)');
    await new Promise((r) => setTimeout(r, 350));
    tap(150);
    tap(150);
    expect(zoomBox().style.transform).toBe('');
  });

  it('zooms with two fingers and ctrl + wheel, and turning the page zooms back out', async () => {
    readerRoutes();
    renderAt('/comics/read/1002');
    await screen.findByRole('img', { name: 'Page 2' });
    const area = screen.getByTestId('comic-page');
    vi.spyOn(zoomBox(), 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 300, height: 400 });
    fireEvent.pointerDown(area, { pointerId: 1, clientX: 140, clientY: 200 });
    fireEvent.pointerDown(area, { pointerId: 2, clientX: 160, clientY: 200 });
    fireEvent.pointerMove(area, { pointerId: 2, clientX: 200, clientY: 200 });
    fireEvent.pointerUp(area, { pointerId: 2, clientX: 200, clientY: 200 });
    fireEvent.pointerUp(area, { pointerId: 1, clientX: 140, clientY: 200 });
    expect(zoomBox().style.transform).toContain('scale(3)');
    expect(screen.getByRole('img', { name: 'Page 2' })).toBeInTheDocument(); // not a page turn
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(screen.getByRole('img', { name: 'Page 3' })).toBeInTheDocument();
    expect(zoomBox().style.transform).toBe('');
    expect(wheel(area, { ctrlKey: true, deltaY: -100, clientX: 150, clientY: 200 }).defaultPrevented).toBe(true);
    expect(zoomBox().style.transform).toMatch(/scale\(1\.6/);
    // A plain wheel scrolls, it doesn't zoom.
    expect(wheel(area, { ctrlKey: false, deltaY: -100, clientX: 150, clientY: 200 }).defaultPrevented).toBe(false);
    expect(zoomBox().style.transform).toMatch(/scale\(1\.6/);
    fireEvent.keyDown(window, { key: '0' });
    expect(zoomBox().style.transform).toBe('');
  });
});

describe('spread and zoom helpers', () => {
  it('pairs pages after the cover, with wide pages alone', () => {
    expect(spreadsFor(6)).toEqual([[0], [1, 2], [3, 4], [5]]);
    expect(spreadsFor(6, new Set([2]))).toEqual([[0], [1], [2], [3, 4], [5]]);
    expect(spreadsFor(3, new Set(), false)).toEqual([[0], [1], [2]]);
    expect(spreadsFor(0)).toEqual([]);
    expect(spreadIndexOf([[0], [1, 2]], 2)).toBe(1);
    expect(spreadIndexOf([[0], [1, 2]], 9)).toBe(0);
  });

  it('knows when to show two pages', () => {
    expect(showTwo('auto', 1280, 800)).toBe(true);
    expect(showTwo('auto', 390, 844)).toBe(false);
    expect(showTwo('auto', 600, 400)).toBe(false); // too small
    expect(showTwo('double', 390, 844)).toBe(true);
    expect(showTwo('single', 1280, 800)).toBe(false);
  });

  it('keeps a zoomed page covering its box', () => {
    expect(clampZoom({ scale: 1, x: 5, y: 5 }, 300, 400)).toEqual(NO_ZOOM);
    expect(clampZoom({ scale: 9, x: 0, y: 0 }, 300, 400).scale).toBe(4);
    expect(clampZoom({ scale: 2, x: 50, y: -1000 }, 300, 400)).toEqual({ scale: 2, x: 0, y: -400 });
    // Zooming around a point keeps it in place.
    const z = zoomAt(NO_ZOOM, 2, 150, 200, 300, 400);
    expect(z).toEqual({ scale: 2, x: -150, y: -200 });
    expect((150 - z.x) / z.scale).toBe(150);
  });
});

describe('reader helpers', () => {
  it('knows which way pages go', () => {
    expect(rightToLeft('auto', true)).toBe(true);
    expect(rightToLeft('auto', false)).toBe(false);
    expect(rightToLeft('ltr', true)).toBe(false);
    expect(rightToLeft('rtl', false)).toBe(true);
    // The series' own order wins.
    expect(rightToLeft('ltr', false, 'rtl')).toBe(true);
    expect(rightToLeft('auto', true, 'ltr')).toBe(false);
    expect(rightToLeft('auto', true, 'auto')).toBe(true);
  });

  it('writes a magazine issue date', () => {
    expect(issueDate('2024-05-01')).toBe('May 2024');
    expect(issueDate('2024-05-15')).toBe('May 15, 2024');
    expect(issueDate('2024-13-01')).toBeNull();
    expect(issueDate(null)).toBeNull();
    expect(issueDate('soon')).toBeNull();
  });

  it('splits a tap into back, menu and forward', () => {
    expect(tapZone(10, 300, false)).toBe('back');
    expect(tapZone(150, 300, false)).toBe('menu');
    expect(tapZone(290, 300, false)).toBe('forward');
    expect(tapZone(10, 300, true)).toBe('forward');
    expect(tapZone(10, 0, false)).toBe('forward');
  });
});
