// Every search shows it's working from the moment it starts: the old answer
// goes, a spinner and "Searching…" in the button, what it's looking for and
// placeholders where the results go, and a line when it takes long. Then
// results, "nothing found" or an error.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import ChapterFinder from './components/ChapterFinder.jsx';
import { CoverSearch } from './components/FixBook.jsx';
import { LEAST_MS, SLOW_LINE, SLOW_MS } from './components/Searching.jsx';
import AutoCollections from './pages/AutoCollections.jsx';
import Comics from './pages/Comics.jsx';
import Logs from './pages/Logs.jsx';
import Matching from './pages/Matching.jsx';
import Search from './pages/Search.jsx';

// Answers wait until the test lets them go: `server.answer(path, body)`, which
// also lets the moment pass that a spinner stays at least.
// Paths in `ready` are answered at once.
function slowServer(ready = {}) {
  const waiting = [];
  const asked = [];
  const reply = (status, body) => ({ ok: status < 300, status, json: () => Promise.resolve(body) });
  vi.stubGlobal('fetch', vi.fn((url) => {
    const path = url.replace('/api', '');
    asked.push(path);
    if (path in ready) return Promise.resolve(reply(200, ready[path]));
    return new Promise((resolve) => waiting.push({ path, resolve }));
  }));
  return {
    asked,
    answer: (path, body, status = 200) => act(async () => {
      const i = waiting.findIndex((w) => w.path === path);
      if (i < 0) throw new Error(`nothing is waiting for ${path}; waiting: ${waiting.map((w) => w.path).join(', ')}`);
      waiting.splice(i, 1)[0].resolve(reply(status, body));
      await vi.advanceTimersByTimeAsync(LEAST_MS);
    }),
  };
}

const show = (page, at = '/') => render(<MemoryRouter initialEntries={[at]}>{page}</MemoryRouter>);
const card = (id, title) => ({ id, title, author: null, cover: null, progress: null });
const found = (...books) => ({ books, series: [], authors: [] });
const LIBS = { '/libraries': [{ id: 'lib', name: 'Books' }] };

// What a search for `words` on its way looks like.
function expectSearching(words) {
  expect(screen.getByRole('button', { name: 'Searching…' })).toBeInTheDocument();
  expect(screen.getByTestId('spinner')).toBeInTheDocument();
  expect(screen.getByTestId('placeholders')).toBeInTheDocument();
  // Read out by screen readers; the placeholders themselves aren't.
  const line = screen.getByText(words ? `Searching for “${words}”` : 'Searching…', { selector: 'p' });
  expect(line.parentElement).toHaveAttribute('aria-live', 'polite');
  expect(screen.queryByText(/Nothing found/)).not.toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(screen.getByTestId('placeholders')).toHaveAttribute('aria-hidden', 'true');
}

function expectDone() {
  expect(screen.queryByRole('button', { name: 'Searching…' })).not.toBeInTheDocument();
  expect(screen.queryByTestId('spinner')).not.toBeInTheDocument();
  expect(screen.queryByTestId('placeholders')).not.toBeInTheDocument();
  expect(screen.queryByText(/^Searching/)).not.toBeInTheDocument();
}

// Time runs as usual, and tests can skip ahead.
beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the library search', () => {
  it('shows it is working at once, then the results', async () => {
    const server = slowServer(LIBS);
    show(<Search />);
    const user = userEvent.setup();
    expectDone();
    await user.type(screen.getByLabelText('Search'), 'rama');
    await user.click(screen.getByRole('button', { name: 'Search' }));
    expectSearching('rama');
    await server.answer('/libraries/lib/search?q=rama', found(card('r', 'Rama II')));
    expect(screen.getByRole('link', { name: 'Rama II' })).toBeInTheDocument();
    expectDone();
  });

  it('clears the old results while it looks, and says when nothing is found', async () => {
    const server = slowServer(LIBS);
    show(<Search />);
    const user = userEvent.setup();
    const box = screen.getByLabelText('Search');
    await user.type(box, 'rama{Enter}');
    await server.answer('/libraries/lib/search?q=rama', found(card('r', 'Rama II')));
    await user.clear(box);
    await user.type(box, 'zzz{Enter}');
    expectSearching('zzz');
    expect(screen.queryByRole('link', { name: 'Rama II' })).not.toBeInTheDocument();
    await server.answer('/libraries/lib/search?q=zzz', found());
    expect(screen.getByText('Nothing found for “zzz”.')).toBeInTheDocument();
    expectDone();
  });

  it('takes "nothing found" away the moment Search is pressed again, for new or the same words', async () => {
    const server = slowServer(LIBS);
    show(<Search />);
    const user = userEvent.setup();
    const box = screen.getByLabelText('Search');
    await user.type(box, 'zzz{Enter}');
    await server.answer('/libraries/lib/search?q=zzz', found());
    expect(screen.getByText('Nothing found for “zzz”.')).toBeInTheDocument();
    await user.clear(box);
    await user.type(box, 'qqq');
    await user.click(screen.getByRole('button', { name: 'Search' }));
    // No answer has come yet.
    expectSearching('qqq');
    await server.answer('/libraries/lib/search?q=qqq', found());
    expect(screen.getByText('Nothing found for “qqq”.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Search' }));
    expectSearching('qqq');
    await server.answer('/libraries/lib/search?q=qqq', { detail: 'Audiobookshelf isn’t answering.' }, 502);
    expect(screen.getByRole('alert')).toBeInTheDocument();
    // An error goes the same way (expectSearching looks for one).
    await user.click(screen.getByRole('button', { name: 'Search' }));
    expectSearching('qqq');
  });

  it('shows the spinner for a moment even when the answer is instant', async () => {
    slowServer({ ...LIBS, '/libraries/lib/search?q=rama': found(card('r', 'Rama II')) });
    vi.useFakeTimers();
    show(<Search />);
    const box = screen.getByLabelText('Search');
    await act(async () => {
      fireEvent.change(box, { target: { value: 'rama' } });
      fireEvent.submit(box.form);
    });
    await act(async () => vi.advanceTimersByTimeAsync(LEAST_MS - 1));
    expectSearching('rama');
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(screen.getByRole('link', { name: 'Rama II' })).toBeInTheDocument();
    expectDone();
  });

  it('shows the error in place of the placeholders', async () => {
    const server = slowServer(LIBS);
    show(<Search />);
    await userEvent.type(screen.getByLabelText('Search'), 'rama{Enter}');
    expectSearching('rama');
    await server.answer('/libraries/lib/search?q=rama', { detail: 'Audiobookshelf isn’t answering.' }, 502);
    expect(screen.getByRole('alert')).toHaveTextContent('Audiobookshelf isn’t answering.');
    expectDone();
  });

  it('never lets an older answer replace a newer one', async () => {
    const server = slowServer(LIBS);
    show(<Search />);
    const user = userEvent.setup();
    const box = screen.getByLabelText('Search');
    await user.type(box, 'rama{Enter}');
    await user.clear(box);
    await user.type(box, 'dune{Enter}');
    // The older search's answer comes first: still looking for the newer one.
    await server.answer('/libraries/lib/search?q=rama', found(card('r', 'Rama II')));
    expectSearching('dune');
    expect(screen.queryByRole('link', { name: 'Rama II' })).not.toBeInTheDocument();
    await server.answer('/libraries/lib/search?q=dune', found(card('d', 'Dune')));
    expect(screen.getByRole('link', { name: 'Dune' })).toBeInTheDocument();
    // And when the older one comes last.
    await user.clear(box);
    await user.type(box, 'rama{Enter}');
    await user.clear(box);
    await user.type(box, 'dune{Enter}');
    await server.answer('/libraries/lib/search?q=dune', found(card('d', 'Dune')));
    await server.answer('/libraries/lib/search?q=rama', { detail: 'Too late.' }, 500);
    expect(screen.getByRole('link', { name: 'Dune' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expectDone();
  });

  it('asks once when the same words are sent twice', async () => {
    const server = slowServer(LIBS);
    show(<Search />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Search'), 'rama{Enter}');
    await user.click(screen.getByRole('button', { name: 'Searching…' }));
    expect(server.asked.filter((p) => p.includes('/search'))).toHaveLength(1);
    expectSearching('rama');
  });

  it('says it is still looking after a while, counting from the newest search', async () => {
    const server = slowServer(LIBS);
    vi.useFakeTimers();
    show(<Search />);
    const box = screen.getByLabelText('Search');
    const ask = (words) => act(async () => {
      fireEvent.change(box, { target: { value: words } });
      fireEvent.submit(box.form);
    });
    const wait = (ms) => act(async () => vi.advanceTimersByTime(ms));
    await ask('rama');
    await wait(SLOW_MS - 1000);
    expect(screen.queryByText(SLOW_LINE)).not.toBeInTheDocument();
    await ask('dune');
    await wait(SLOW_MS - 1000);
    expect(screen.queryByText(SLOW_LINE)).not.toBeInTheDocument();
    await wait(1000);
    expect(screen.getByText(SLOW_LINE)).not.toHaveClass('sr-only');
    expect(screen.getByTestId('placeholders')).toBeInTheDocument();
    await server.answer('/libraries/lib/search?q=dune', found(card('d', 'Dune')));
    expect(screen.queryByText(SLOW_LINE)).not.toBeInTheDocument();
  });

  it('moves only for people who haven’t asked for less motion', async () => {
    slowServer(LIBS);
    show(<Search />);
    await userEvent.type(screen.getByLabelText('Search'), 'rama{Enter}');
    for (const [id, name] of [['placeholders', 'animate-pulse'], ['spinner', 'animate-spin']]) {
      expect(screen.getByTestId(id)).toHaveClass(`motion-safe:${name}`);
      expect(screen.getByTestId(id)).not.toHaveClass(name);
    }
  });
});

describe('the other searches', () => {
  it('Find a comic', async () => {
    const shelf = { items: [], page: 1, pages: 1, total: 0 };
    const server = slowServer({ '/comics/libraries': [{ id: 1, name: 'Comics' }], '/comics/libraries/1/series?sort=name&page=1&size=60': shelf });
    show(<Routes><Route path="/comics/:libraryId" element={<Comics />} /></Routes>, '/comics/1');
    await screen.findByText('No comics here.');
    await userEvent.type(screen.getByLabelText('Find a comic'), 'saga{Enter}');
    expectSearching('saga');
    await server.answer('/comics/search?q=saga', []);
    expect(screen.getByText('Nothing found for “saga”.')).toBeInTheDocument();
    expectDone();
  });

  it('covers, in Fix this book and Choose my cover', async () => {
    const server = slowServer();
    show(<CoverSearch itemId="b1" title="Dune" author="" onPick={() => {}} />);
    const path = '/items/b1/covers?provider=best&title=Dune&author=';
    await userEvent.click(screen.getByRole('button', { name: 'Search' }));
    expectSearching('Dune');
    await server.answer(path, { results: [] });
    expect(screen.getByText(/Nothing found for “Dune”/)).toHaveTextContent('Try other words or another place.');
    await userEvent.click(screen.getByRole('button', { name: 'Search' }));
    expectSearching('Dune');
    await server.answer(path, { results: [{ token: 't', picture: '/p', from: 'itunes' }] });
    expect(screen.getByRole('button', { name: 'Use cover 1 from itunes' })).toBeInTheDocument();
    expectDone();
  });

  it('Find chapters: the look-up, the search, and a typed ASIN winning over a search', async () => {
    const book = { id: 'b1', title: 'Dune', duration: 3600, chapters: 0, files: 1, file_types: ['mp3'], asin: null };
    const preview = {
      book, asin: 'B08G9PRS1K', region: 'us', problem: null,
      audible: {
        length: 3600, intro: 0, outro: 0, accurate: true, found: 1, warn_percent: 1, suggested: 'as_is',
        ways: { as_is: { chapters: [{ title: 'One', start: 0, end: 3600 }], percent_off: 0 } },
      },
    };
    const server = slowServer();
    show(<ChapterFinder itemId="b1" />);
    // Opening it looks the book up, then searches for it by itself.
    expectSearching();
    await server.answer('/admin/chapters/b1?region=us', { ...preview, asin: null, audible: null });
    expectSearching('Dune');
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Or type the ASIN'), 'B08G9PRS1K');
    await user.click(screen.getByRole('button', { name: 'Look up' }));
    await server.answer('/admin/chapters/b1/matches?region=us', {
      book, search: { title: 'Dune', author: '', region: 'us' }, suggested: 'B000ABRIDG', warn_percent: 1,
      matches: [{ asin: 'B000ABRIDG', title: 'Dune', length: 3600, percent_off: 0 }],
    });
    expectSearching('B08G9PRS1K');
    await server.answer('/admin/chapters/b1?region=us&asin=B08G9PRS1K', preview);
    expect(screen.getByText('Audible has 1 chapters for B08G9PRS1K.')).toBeInTheDocument();
    expect(server.asked.some((p) => p.includes('B000ABRIDG'))).toBe(false);
    expectDone();
    // Searching again takes those chapters away at once, and then "nothing found".
    const again = '/admin/chapters/b1/matches?region=us&title=Dune&author=';
    for (let i = 0; i < 2; i += 1) {
      if (!screen.queryByLabelText('Title')) await user.click(screen.getByRole('button', { name: /^Search Audible/ }));
      const title = screen.getByLabelText('Title');
      await user.clear(title);
      await user.type(title, 'Dune');
      await user.click(screen.getByRole('button', { name: 'Search Audible' }));
      expectSearching('Dune');
      expect(screen.queryByText(/Audible has 1 chapters/)).not.toBeInTheDocument();
      await server.answer(again, { book, search: { title: 'Dune', author: '', region: 'us' }, suggested: null, warn_percent: 1, matches: [] });
      expect(screen.getByText(/Nothing found for “Dune”/)).toBeInTheDocument();
      expectDone();
    }
  });

  it('Matching: Search Audible, with the old list and messages gone at once', async () => {
    const result = { asin: 'B0OLD', title: 'Dune (old)', author: 'Frank Herbert', length: 3600, percent_off: 0, score: 70 };
    const server = slowServer({
      '/admin/matching': {
        status: { connection: { state: 'listening', detail: 'Listening.' }, run: { total: 0, done: 0 }, audible: null },
        counts: { matched: 0, chapters: 0, look: 1, skipped: 0 }, settings: { auto: true, chapters: true, threshold: 85 },
        look: [{ item_id: 'b1', kind: 'match', title: 'Dune', author: null, reason: 'Not sure.', results: [result],
          book: { title: 'Dune', author: 'Frank Herbert', duration: 3600, cover: null } }],
        history: [], skipped: [],
      },
    });
    show(<Matching />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Search with other words' }));
    await user.click(screen.getByRole('button', { name: 'Search Audible' }));
    expectSearching('Dune by Frank Herbert');
    expect(screen.queryByText('Dune (old)')).not.toBeInTheDocument();
    const path = '/admin/matching/books/b1/search?title=Dune&author=Frank+Herbert';
    await server.answer(path, { detail: 'Audible isn’t answering.' }, 502);
    expect(screen.getByRole('alert')).toHaveTextContent('Audible isn’t answering.');
    expect(screen.queryByText('Dune (old)')).not.toBeInTheDocument();
    expectDone();
    await user.click(screen.getByRole('button', { name: 'Search Audible' }));
    expectSearching('Dune by Frank Herbert');
    await server.answer(path, { results: [] });
    expect(screen.getByText(/Nothing found for “Dune by Frank Herbert”/)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expectDone();
    await user.click(screen.getByRole('button', { name: 'Search Audible' }));
    expectSearching('Dune by Frank Herbert');
  });

  it('See which books, dropped when the choices change', async () => {
    const server = slowServer({ '/admin/collection-rules': { rules: [], lists: null, lists_problem: null } });
    show(<AutoCollections />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'New automatic collection' }));
    const name = screen.getByLabelText('Series name');
    await user.type(name, 'Rama');
    await user.click(screen.getByRole('button', { name: 'See which books' }));
    expectSearching('Rama');
    await user.type(name, ' II');
    expectDone();
    await server.answer('/admin/collection-rules/preview', { count: 1, titles: ['Rama'] });
    expect(screen.queryByText('1 book:')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'See which books' }));
    await server.answer('/admin/collection-rules/preview', { count: 0, titles: [] });
    expect(screen.getByRole('status')).toHaveTextContent('Nothing found for “Rama II”.');
    expectDone();
  });

  it('Logs keep their lines while it looks as you type', async () => {
    const line = (id, message) => ({ id, time: '2026-12-16T10:00:00', level: 'INFO', logger: 'bookend', message, exception: null });
    const server = slowServer();
    show(<Logs />);
    expectSearching();
    await server.answer('/system/logs', { entries: [line(1, 'Started')] });
    expectDone();
    await userEvent.type(screen.getByLabelText('Look for'), 'ab');
    expect(screen.getByRole('button', { name: 'Searching…' })).toBeInTheDocument();
    expect(screen.queryByTestId('placeholders')).not.toBeInTheDocument();
    expect(screen.getByText(/Started/)).toBeInTheDocument();
    // "ab" is the newest; "a" coming later changes nothing.
    await server.answer('/system/logs?q=ab', { entries: [] });
    await server.answer('/system/logs?q=a', { entries: [line(1, 'Started')] });
    expect(screen.getByText('Nothing found for “ab”.')).toBeInTheDocument();
    expectDone();
    // It's gone with the next letter, and when Refresh asks for the same words.
    await userEvent.type(screen.getByLabelText('Look for'), 'c');
    expect(screen.queryByText(/Nothing found/)).not.toBeInTheDocument();
    expect(screen.getByText('Searching for “abc”')).toBeInTheDocument();
    await server.answer('/system/logs?q=abc', { entries: [] });
    expect(screen.getByText('Nothing found for “abc”.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    expectSearching('abc');
  });
});
