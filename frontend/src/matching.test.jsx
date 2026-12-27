import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import Matching from './pages/Matching.jsx';
import Book from './pages/Book.jsx';
import { PlayerProvider } from './player/PlayerContext.jsx';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const handler = routes[`${init.method || 'GET'} ${url.split('?')[0]}`];
    if (!handler) return reply(404, { detail: 'Not here.' });
    return typeof handler === 'function' ? handler(url, init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const calls = (fetchMock, method, path) =>
  fetchMock.mock.calls.filter(([u, init = {}]) => (init.method || 'GET') === method && u.split('?')[0] === path);

afterEach(() => vi.useRealTimers());

const RESULT = {
  asin: 'B0OTHER456', title: 'The Lone File', subtitle: null, author: 'Andy Weir', narrator: 'Ray Porter',
  year: '2021', length: 3600, percent_off: 0, abridged: false, cover: null, score: 75,
  parts: { title: 35, author: 25, narrator: 15, length: 0 },
};

function page(more = {}) {
  return {
    counts: { matched: 4, chapters: 3, look: 1, skipped: 1 },
    settings: { auto: true, chapters: true, threshold: 85 },
    status: {
      connection: { state: 'listening', detail: 'Listening for new books.' },
      run: { label: '', done: 0, total: 0, current: null },
      waiting: 0,
      audible: null,
    },
    look: [{
      item_id: 'item-solo', title: 'The Lone File', author: 'Andy Weir', kind: 'match', updated_at: 1,
      reason: 'Two Audible books score close (75 and 72). Pick the right one.',
      book: { title: 'The Lone File', author: 'Andy Weir', narrator: 'Ray Porter', duration: 3600, asin: null, cover: null },
      results: [RESULT, { ...RESULT, asin: 'B0OTHER789', score: 72 }],
      chapters: null,
    }],
    skipped: [{ item_id: 'item-phm', title: 'Project Hail Mary', skipped_by: 'Robin', updated_at: 1 }],
    history: [
      { id: 7, item_id: 'item-armada', title: 'Armada', kind: 'match', by: null, at: 1_765_500_000,
        asin: 'B00ARMADA1', score: 96, summary: 'ASIN B00ARMADA1, description, narrators.', undone_at: null, undone_by: null },
      { id: 6, item_id: 'item-armada', title: 'Armada', kind: 'chapters', by: 'Robin', at: 1_765_400_000,
        asin: 'B00ARMADA1', score: null, summary: 'Added 31 chapters.', undone_at: 1_765_450_000, undone_by: 'Robin' },
    ],
    ...more,
  };
}

const renderPage = () => render(<MemoryRouter><Matching /></MemoryRouter>);

describe('the Matching page', () => {
  it('shows the status, the counts, the switches and what waits for a look', async () => {
    mockFetch({ 'GET /api/admin/matching': page() });
    renderPage();
    expect(await screen.findByText('Listening for new books.')).toBeInTheDocument();
    const counts = screen.getAllByRole('definition').map((d) => d.textContent);
    expect(counts).toEqual(['4', '3', '1', '1']);
    expect(screen.getByLabelText(/Match new books automatically/)).toBeChecked();
    expect(screen.getByLabelText(/Add chapters automatically/)).toBeChecked();
    expect(screen.getByLabelText(/Sure enough to match without asking at/)).toHaveValue('85');

    const look = screen.getByRole('list', { name: 'Audible’s closest for The Lone File' });
    const [first] = within(look).getAllByRole('listitem');
    expect(first).toHaveTextContent('Score 75 of 100');
    expect(first).toHaveTextContent('by Andy Weir · read by Ray Porter · 2021');
    expect(screen.getByText(/Two Audible books score close/)).toBeInTheDocument();
    // History: automatic or by whom; an undone change has no Undo.
    expect(screen.getByText(/Automatic ·/)).toBeInTheDocument();
    expect(screen.getByText(/undone by Robin/)).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^Undo:/ })).toHaveLength(1);
  });

  it('uses the picked book', async () => {
    const after = page({ look: [], counts: { matched: 5, chapters: 4, look: 0, skipped: 1 } });
    const fetchMock = mockFetch({
      'GET /api/admin/matching': page(),
      'POST /api/admin/matching/books/item-solo/use': { ...after, outcome: 'done', message: 'Matched to B0OTHER456. Added 3 chapters.' },
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Use this: The Lone File (B0OTHER456)' }));
    expect(await screen.findByText('Matched to B0OTHER456. Added 3 chapters.')).toBeInTheDocument();
    const [[, init]] = calls(fetchMock, 'POST', '/api/admin/matching/books/item-solo/use');
    expect(JSON.parse(init.body)).toEqual({ asin: 'B0OTHER456' });
    expect(screen.getByText('Nothing waiting.')).toBeInTheDocument();
  });

  it('searches again with other words, saving nothing', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/matching': page(),
      'GET /api/admin/matching/books/item-solo/search': { results: [{ ...RESULT, asin: 'B0NEWONE11', title: 'Lone File' }] },
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Search with other words' }));
    const title = screen.getByLabelText('Title');
    await userEvent.clear(title);
    await userEvent.type(title, 'Lone File');
    await userEvent.click(screen.getByRole('button', { name: 'Search Audible' }));
    expect(await screen.findByRole('button', { name: 'Use this: Lone File (B0NEWONE11)' })).toBeInTheDocument();
    const [[url]] = calls(fetchMock, 'GET', '/api/admin/matching/books/item-solo/search');
    expect(url).toBe('/api/admin/matching/books/item-solo/search?title=Lone+File&author=Andy+Weir');
  });

  it('turns a switch off', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/matching': page(),
      'PUT /api/admin/matching/settings': page({ settings: { auto: false, chapters: true, threshold: 85 } }),
    });
    renderPage();
    await userEvent.click(await screen.findByLabelText(/Match new books automatically/));
    expect(await screen.findByLabelText(/Match new books automatically/)).not.toBeChecked();
    const [[, init]] = calls(fetchMock, 'PUT', '/api/admin/matching/settings');
    expect(JSON.parse(init.body)).toEqual({ auto: false });
  });

  it('asks before undoing', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/matching': page(),
      'POST /api/admin/matching/changes/7/undo': { ...page(), message: 'Put back what matching filled in.' },
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Undo: matched Armada' }));
    expect(screen.getByText(/Put back what matching filled in \(and take away a cover it added\)\?/)).toBeInTheDocument();
    expect(calls(fetchMock, 'POST', '/api/admin/matching/changes/7/undo')).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Yes, undo' }));
    expect(await screen.findByText('Put back what matching filled in.')).toBeInTheDocument();
    expect(calls(fetchMock, 'POST', '/api/admin/matching/changes/7/undo')).toHaveLength(1);
  });

  it('skips a book and lets it be looked at again', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/matching': page(),
      'POST /api/admin/matching/books/item-solo/skip': page({ look: [] }),
      'DELETE /api/admin/matching/books/item-phm/skip': page({ skipped: [] }),
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'None of these' }));
    expect(await screen.findByText('Nothing waiting.')).toBeInTheDocument();
    await userEvent.click(screen.getByText('Skipped (1)'));
    await userEvent.click(screen.getByRole('button', { name: 'Look again' }));
    expect(calls(fetchMock, 'DELETE', '/api/admin/matching/books/item-phm/skip')).toHaveLength(1);
  });

  it('matches everything now', async () => {
    mockFetch({
      'GET /api/admin/matching': page(),
      'POST /api/admin/matching/run': { ...page(), queued: 12 },
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Match everything now' }));
    expect(await screen.findByText('12 books are in the queue.')).toBeInTheDocument();
  });

  it('says what’s wrong and offers to try again', async () => {
    const until = Math.floor(Date.now() / 1000) + 300;
    const fetchMock = mockFetch({
      'GET /api/admin/matching': page({
        status: {
          connection: { state: 'problem', detail: 'The admin key can’t change books. Tick Can Update for its user in Audiobookshelf.' },
          run: { label: 'Matching new books', done: 2, total: 5, current: 'item-solo' },
          waiting: 3,
          audible: { reason: 'Audible didn’t answer.', until },
        },
      }),
      'POST /api/admin/matching/retry': page(),
    });
    renderPage();
    expect(await screen.findByText(/Tick Can Update/)).toBeInTheDocument();
    expect(screen.getByText('Matching new books: 2 of 5 done.')).toBeInTheDocument();
    expect(screen.getByText(/Audible didn’t answer\. Trying again at/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Try again now' }));
    expect(calls(fetchMock, 'POST', '/api/admin/matching/retry')).toHaveLength(1);
    expect(await screen.findByText('Listening for new books.')).toBeInTheDocument();
  });

  it('looks again only while something is happening', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const busy = page();
    busy.status = { ...busy.status, run: { label: 'Looking through the library', done: 1, total: 4, current: 'x' } };
    const fetchMock = mockFetch({ 'GET /api/admin/matching': busy });
    renderPage();
    await screen.findByText('Looking through the library: 1 of 4 done.');
    await vi.advanceTimersByTimeAsync(4100);
    expect(calls(fetchMock, 'GET', '/api/admin/matching').length).toBeGreaterThanOrEqual(2);

    fetchMock.mockClear();
    mockFetch({ 'GET /api/admin/matching': page() });
    const quiet = vi.mocked(fetch);
    renderPage();
    await screen.findAllByText('Listening for new books.');
    await vi.advanceTimersByTimeAsync(10_000);
    expect(calls(quiet, 'GET', '/api/admin/matching')).toHaveLength(1);
  });
});

describe('Match now on the book page', () => {
  const BOOK = {
    id: 'item-solo', library_id: 'lib-audio', title: 'The Lone File', subtitle: null, authors: [], narrators: [],
    series_list: [], duration: 3600, has_audio: true, ebook: null, published_year: null, progress: null,
    description: null, chapters: [], cover: null,
  };
  const renderBook = (user) =>
    render(
      <MemoryRouter initialEntries={['/book/item-solo']}>
        <PlayerProvider>
          <Routes><Route path="/book/:id" element={<Book user={user} />} /></Routes>
        </PlayerProvider>
      </MemoryRouter>,
    );

  it('matches the book and says what changed', async () => {
    const fetchMock = mockFetch({
      'GET /api/items/item-solo': BOOK,
      'POST /api/admin/matching/books/item-solo': { outcome: 'done', message: 'Matched to B08G9PRS1K (score 100). Added 3 chapters.' },
    });
    renderBook({ is_admin: true });
    await userEvent.click(await screen.findByRole('button', { name: 'Match now' }));
    expect(await screen.findByText(/Matched to B08G9PRS1K \(score 100\)\. Added 3 chapters\./)).toBeInTheDocument();
    expect(calls(fetchMock, 'POST', '/api/admin/matching/books/item-solo')).toHaveLength(1);
    // The book is loaded again to show its new details.
    expect(calls(fetchMock, 'GET', '/api/items/item-solo').length).toBeGreaterThanOrEqual(2);
  });

  it('points to the Matching page when the book needs a look', async () => {
    mockFetch({
      'GET /api/items/item-solo': BOOK,
      'POST /api/admin/matching/books/item-solo': { outcome: 'look', message: 'Needs a look: Audible found nothing for this title and author.' },
    });
    renderBook({ is_admin: true });
    await userEvent.click(await screen.findByRole('button', { name: 'Match now' }));
    expect(await screen.findByRole('link', { name: 'Open Matching' })).toHaveAttribute('href', '/matching');
  });

  it('shows the problem when Audible doesn’t answer', async () => {
    mockFetch({
      'GET /api/items/item-solo': BOOK,
      'POST /api/admin/matching/books/item-solo': () => reply(502, { detail: 'Audible didn’t answer. Try again in a few minutes.' }),
    });
    renderBook({ is_admin: true });
    await userEvent.click(await screen.findByRole('button', { name: 'Match now' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Audible didn’t answer.');
  });

  it('isn’t there for everyone else', async () => {
    mockFetch({ 'GET /api/items/item-solo': BOOK });
    renderBook({ is_admin: false });
    expect(await screen.findByRole('heading', { name: 'The Lone File' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Match now' })).not.toBeInTheDocument();
  });
});
