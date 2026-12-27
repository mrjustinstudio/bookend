import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import Chapters from './pages/Chapters.jsx';
import ChapterFinder from './components/ChapterFinder.jsx';
import Book from './pages/Book.jsx';
import { PlayerProvider } from './player/PlayerContext.jsx';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

// Routes are matched on "METHOD path" with the query string left off; a
// handler gets the full address and the request.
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

const BOOK_NOW = {
  id: 'item-solo', title: 'The Lone File', duration: 3600, chapters: 0, files: 1, file_types: ['mp3'],
  asin: 'B08G9PRS1K', has_audio: true,
};
const chapters = (starts, end = 3600) =>
  starts.map((start, i) => ({
    title: ['Opening Credits', 'Chapter 1', 'Chapter 2'][i], start, end: starts[i + 1] ?? end,
  }));
const PREVIEW = {
  book: BOOK_NOW,
  asin: 'B08G9PRS1K',
  region: 'us',
  problem: null,
  audible: {
    length: 3605, intro: 2, outro: 3, accurate: true, found: 3, warn_percent: 1,
    suggested: 'no_intro',
    ways: {
      as_is: { chapters: chapters([0, 62, 1862]), percent_off: -0.14 },
      no_intro: { chapters: chapters([0, 60, 1860]), percent_off: 0 },
    },
  },
};

// The book on Audible: its abridged copy first (as Audible may list it), then
// the right one.
const MATCHES = {
  book: { ...BOOK_NOW, asin: null, author: 'Andy Weir' },
  search: { title: 'The Lone File', author: 'Andy Weir', region: 'us' },
  suggested: 'B08G9PRS1K',
  warn_percent: 1,
  matches: [
    { asin: 'B000ABRIDG', title: 'The Lone File', subtitle: null, author: 'Andy Weir', narrator: 'Someone Quick',
      year: null, length: 1860, percent_off: 93.55, abridged: true, cover: '/api/admin/chapters/covers/41abc._SL500_.jpg' },
    { asin: 'B08G9PRS1K', title: 'The Lone File', subtitle: 'A Novel', author: 'Andy Weir', narrator: 'Ray Porter',
      year: '2021', length: 3600, percent_off: 0, abridged: false, cover: null },
  ],
};

// A book with no ASIN: the first look has nothing to show, the search finds
// MATCHES, and a picked ASIN shows Audible's list.
function noAsinRoutes(matches = MATCHES) {
  return {
    'GET /api/admin/chapters/item-solo': (url) => {
      const asin = new URLSearchParams(url.split('?')[1]).get('asin');
      const book = { ...BOOK_NOW, asin: null };
      return reply(200, asin ? { ...PREVIEW, asin, book } : { ...PREVIEW, asin: null, audible: null, book });
    },
    'GET /api/admin/chapters/item-solo/matches': matches,
  };
}

function renderFinder(props = {}) {
  return render(
    <MemoryRouter>
      <ChapterFinder itemId="item-solo" {...props} />
    </MemoryRouter>,
  );
}

describe('Find chapters', () => {
  it('shows Audible’s list fitted to the file, and saves nothing until asked', async () => {
    const fetchMock = mockFetch({ 'GET /api/admin/chapters/item-solo': PREVIEW });
    renderFinder();
    expect(await screen.findByText('Audible has 3 chapters for B08G9PRS1K.')).toBeInTheDocument();
    expect(screen.getByText(/This book has no chapters now\. 1 MP3 file, 1:00:00 long\./)).toBeInTheDocument();
    expect(screen.getByText('Audible’s length 1:00:05 · this file 1:00:00')).toBeInTheDocument();
    expect(screen.getByLabelText('ASIN')).toHaveValue('B08G9PRS1K');
    // The closer fit is picked: this copy has no Audible intro.
    const tick = screen.getByRole('checkbox', { name: /no “This is Audible” intro \(moves every chapter 2 s earlier\)/ });
    expect(tick).toBeChecked();
    const list = screen.getByRole('list', { name: 'Chapters to save' });
    expect(within(list).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'Opening Credits0:00', 'Chapter 11:00', 'Chapter 231:00',
    ]);
    expect(screen.getByText('The lengths match (0% apart).')).toBeInTheDocument();
    await userEvent.click(tick);
    expect(within(list).getAllByRole('listitem')[1]).toHaveTextContent('Chapter 11:02');
    expect(screen.getByText(/The lengths match \(0.14% apart\)\. Changing the tick above makes them closer\./)).toBeInTheDocument();
    expect(calls(fetchMock, 'POST', '/api/admin/chapters/item-solo')).toHaveLength(0);
    expect(fetchMock.mock.calls[0][0]).toBe('/api/admin/chapters/item-solo?region=us');
  });

  it('saves the chosen list when Save chapters is pressed', async () => {
    const onSaved = vi.fn();
    const fetchMock = mockFetch({
      'GET /api/admin/chapters/item-solo': PREVIEW,
      'POST /api/admin/chapters/item-solo': { saved: 3, changed: true, chapters: [] },
    });
    renderFinder({ onSaved });
    await userEvent.click(await screen.findByRole('button', { name: 'Save chapters' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Saved 3 chapters to Audiobookshelf.');
    const [[, init]] = calls(fetchMock, 'POST', '/api/admin/chapters/item-solo');
    expect(JSON.parse(init.body)).toEqual({
      asin: 'B08G9PRS1K', region: 'us', no_intro: true, count: 3, keep_asin: false,
    });
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ saved: 3 }), 'B08G9PRS1K');
    expect(screen.queryByRole('button', { name: 'Save chapters' })).not.toBeInTheDocument();
    // The book already has this ASIN, so there's nothing to tick about it.
    expect(screen.queryByLabelText(/Also save the ASIN/)).not.toBeInTheDocument();
  });

  it('warns when the lengths are far apart', async () => {
    const far = {
      ...PREVIEW,
      audible: {
        ...PREVIEW.audible, suggested: 'as_is', ways: { as_is: { chapters: chapters([0, 62]), percent_off: -16.78 } },
      },
    };
    mockFetch({ 'GET /api/admin/chapters/item-solo': far });
    renderFinder();
    expect(await screen.findByText(/The lengths differ by 16.78%\. This may be a different recording/)).toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });

  it('finds the book on Audible when it has no ASIN, picks the closest length and shows its chapters', async () => {
    const fetchMock = mockFetch(noAsinRoutes());
    renderFinder();
    expect(await screen.findByText('Audible has 3 chapters for B08G9PRS1K.')).toBeInTheDocument();
    expect(screen.getByText(/1:00:00 long\. No ASIN in Audiobookshelf\./)).toBeInTheDocument();
    // Looked up as the book is, then searched by what Audiobookshelf has for it.
    expect(fetchMock.mock.calls.map(([u]) => u)).toEqual([
      '/api/admin/chapters/item-solo?region=us',
      '/api/admin/chapters/item-solo/matches?region=us',
      '/api/admin/chapters/item-solo?region=us&asin=B08G9PRS1K',
    ]);
    expect(screen.getByLabelText('Title')).toHaveValue('The Lone File');
    expect(screen.getByLabelText('Author')).toHaveValue('Andy Weir');
    const picks = screen.getAllByRole('radio');
    expect(picks).toHaveLength(2);
    // Audible put the abridged one first; the one closest in length is picked.
    expect(picks[0]).not.toBeChecked();
    expect(picks[1]).toBeChecked();
    expect(screen.getByText('The Lone File (abridged)')).toBeInTheDocument();
    expect(screen.getByText('Audible 31 min · your file 1 h, 93.55% apart')).toBeInTheDocument();
    expect(screen.getByText('The Lone File: A Novel')).toBeInTheDocument();
    expect(screen.getByText('by Andy Weir · read by Ray Porter · 2021')).toBeInTheDocument();
    expect(screen.getByText('Audible 1 h · your file 1 h, the same length')).toBeInTheDocument();
    expect(document.querySelector('img[src="/api/admin/chapters/covers/41abc._SL500_.jpg"]')).not.toBeNull();
    expect(screen.getByLabelText('Or type the ASIN')).toHaveValue('B08G9PRS1K');
    // Picking another one shows its chapters instead.
    await userEvent.click(picks[0]);
    await vi.waitFor(() =>
      expect(fetchMock.mock.calls.at(-1)[0]).toBe('/api/admin/chapters/item-solo?region=us&asin=B000ABRIDG'));
    expect(picks[0]).toBeChecked();
    expect(calls(fetchMock, 'POST', '/api/admin/chapters/item-solo')).toHaveLength(0);
  });

  it('saves the ASIN on the book only when that is ticked', async () => {
    const onSaved = vi.fn();
    const fetchMock = mockFetch({
      ...noAsinRoutes(),
      'POST /api/admin/chapters/item-solo': { saved: 3, changed: true, chapters: [], asin_saved: true },
    });
    renderFinder({ onSaved });
    const keep = await screen.findByLabelText(/Also save the ASIN B08G9PRS1K on this book in Audiobookshelf/);
    expect(keep).not.toBeChecked();
    await userEvent.click(keep);
    expect(screen.getByText(/for every app, and the ASIN with them\./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Save chapters' }));
    expect(await screen.findByRole('status')).toHaveTextContent('The ASIN B08G9PRS1K is saved on the book too.');
    const [[, init]] = calls(fetchMock, 'POST', '/api/admin/chapters/item-solo');
    expect(JSON.parse(init.body)).toMatchObject({ asin: 'B08G9PRS1K', keep_asin: true });
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ asin_saved: true }), 'B08G9PRS1K');
  });

  it('searches again with what is typed, and still takes a typed ASIN', async () => {
    const fetchMock = mockFetch(noAsinRoutes({ ...MATCHES, matches: [], suggested: null }));
    renderFinder();
    expect(await screen.findByText(/Nothing found for “The Lone File”/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save chapters' })).not.toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText('Title'));
    await userEvent.click(screen.getByRole('button', { name: 'Search Audible' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Type the book’s title');
    await userEvent.type(screen.getByLabelText('Title'), 'Lone File');
    await userEvent.clear(screen.getByLabelText('Author'));
    await userEvent.selectOptions(screen.getByLabelText('Audible store'), 'uk');
    await userEvent.click(screen.getByRole('button', { name: 'Search Audible' }));
    await vi.waitFor(() => expect(calls(fetchMock, 'GET', '/api/admin/chapters/item-solo/matches')).toHaveLength(2));
    expect(calls(fetchMock, 'GET', '/api/admin/chapters/item-solo/matches')[1][0])
      .toBe('/api/admin/chapters/item-solo/matches?region=uk&title=Lone+File&author=');
    // The ASIN box is still there for when the search can't find it.
    const box = screen.getByLabelText('Or type the ASIN');
    await userEvent.type(box, 'B08G');
    await userEvent.click(screen.getByRole('button', { name: 'Look up' }));
    expect(screen.getByText('An ASIN is 10 letters and numbers, like B08G9PRS1K.')).toBeInTheDocument();
    await userEvent.type(box, '9PRS1K');
    await userEvent.click(screen.getByRole('button', { name: 'Look up' }));
    expect(await screen.findByText('Audible has 3 chapters for B08G9PRS1K.')).toBeInTheDocument();
    expect(fetchMock.mock.calls.at(-1)[0]).toBe('/api/admin/chapters/item-solo?region=uk&asin=B08G9PRS1K');
  });

  it('can search Audible for a book that has an ASIN too', async () => {
    const fetchMock = mockFetch({ ...noAsinRoutes(), 'GET /api/admin/chapters/item-solo': PREVIEW });
    renderFinder();
    expect(await screen.findByText('Audible has 3 chapters for B08G9PRS1K.')).toBeInTheDocument();
    expect(screen.queryByLabelText('Title')).not.toBeInTheDocument();
    expect(calls(fetchMock, 'GET', '/api/admin/chapters/item-solo/matches')).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Search Audible for this book' }));
    expect(await screen.findAllByRole('radio')).toHaveLength(2);
  });

  it('says when Audible has no list for that ASIN', async () => {
    mockFetch({
      'GET /api/admin/chapters/item-solo': {
        ...PREVIEW, audible: null, problem: 'Audible’s chapters weren’t found for that ASIN in that region.',
      },
    });
    renderFinder();
    expect(await screen.findByRole('alert')).toHaveTextContent('weren’t found');
    expect(screen.getByLabelText('ASIN')).toHaveValue('B08G9PRS1K');
    expect(screen.queryByRole('button', { name: 'Save chapters' })).not.toBeInTheDocument();
  });
});

describe('the Chapters page', () => {
  const MISSING = {
    checked: 40,
    books: [
      { id: 'item-solo', library_id: 'lib-audio', library: 'Audiobooks', title: 'The Lone File', author: 'Andy Weir',
        duration: 3600, chapters: 0, files: 1, asin: 'B08G9PRS1K', cover: null },
      { id: 'item-two', library_id: 'lib-audio', library: 'Audiobooks', title: 'One Long Part', author: null,
        duration: 7200, chapters: 1, files: 1, asin: null, cover: null },
    ],
  };

  it('lists audiobooks without chapters and finds chapters for one', async () => {
    mockFetch({ 'GET /api/admin/chapters/missing': MISSING, 'GET /api/admin/chapters/item-solo': PREVIEW });
    render(<MemoryRouter><Chapters /></MemoryRouter>);
    expect(await screen.findByText('2 of 40 audiobooks have one chapter or none.')).toBeInTheDocument();
    expect(screen.getByText('Andy Weir · 1 h · 1 file · no chapters · ASIN B08G9PRS1K · Audiobooks')).toBeInTheDocument();
    expect(screen.getByText('2 h · 1 file · one chapter · no ASIN · Audiobooks')).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText('Only books with an ASIN'));
    expect(screen.queryByText('One Long Part')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Find chapters' }));
    expect(await screen.findByText('Audible has 3 chapters for B08G9PRS1K.')).toBeInTheDocument();
  });

  it('says so when every audiobook has chapters', async () => {
    mockFetch({ 'GET /api/admin/chapters/missing': { checked: 12, books: [] } });
    render(<MemoryRouter><Chapters /></MemoryRouter>);
    expect(await screen.findByText('All 12 audiobooks have chapters.')).toBeInTheDocument();
  });
});

describe('the book page', () => {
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

  it('gives admins Find chapters for audiobooks', async () => {
    mockFetch({ 'GET /api/items/item-solo': BOOK, 'GET /api/admin/chapters/item-solo': PREVIEW });
    renderBook({ is_admin: true });
    await userEvent.click(await screen.findByRole('button', { name: 'Find chapters' }));
    expect(await screen.findByText('Audible has 3 chapters for B08G9PRS1K.')).toBeInTheDocument();
  });

  it('doesn’t show it to everyone else', async () => {
    mockFetch({ 'GET /api/items/item-solo': BOOK });
    renderBook({ is_admin: false });
    expect(await screen.findByRole('heading', { name: 'The Lone File' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Find chapters' })).not.toBeInTheDocument();
  });
});
