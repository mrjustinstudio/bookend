// Links from other apps (Requestarr) arrive as /search?q=<title>, maybe with
// &kind=audiobook, ebook or comic. The search runs at once; when exactly one
// result has that very title (and kind), its page opens in place of Search.
// The address follows what's typed, typing searches once it pauses, and
// typed words never open a page alone.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter, Route, Routes, useLocation, useNavigate, useParams } from 'react-router';
import { noteInApp } from './inApp.js';
import Search, { onlyMatch, plainTitle } from './pages/Search.jsx';

const book = (id, title, more = {}) => ({
  id, title, subtitle: null, author: null, cover: null, progress: null, has_audio: false, ebook_format: null, ...more,
});
const audio = (id, title, more) => book(id, title, { has_audio: true, ...more });
const ebook = (id, title, more) => book(id, title, { ebook_format: 'epub', ...more });
const comic = (id, name) => ({ id, name, library_id: 3, pages: 20, cover: null });
const found = (...books) => ({ books, series: [], authors: [] });
const READER = { sees_comics: false };
const COMIC_READER = { sees_comics: true };

// Answers every path in `answers` at once (after the /api in front).
function server(answers) {
  const asked = [];
  vi.stubGlobal('fetch', vi.fn((url) => {
    const path = url.replace('/api', '');
    asked.push(path);
    const body = path in answers ? answers[path] : { detail: `nothing at ${path}` };
    const status = path in answers ? 200 : 404;
    return Promise.resolve({ ok: status < 300, status, json: () => Promise.resolve(body) });
  }));
  return asked;
}
const libs = (byLib) => ({
  '/libraries': Object.keys(byLib).map((id) => ({ id, name: id })),
  ...Object.fromEntries(Object.entries(byLib).map(([id, [q, answer]]) => [`/libraries/${id}/search?q=${q}`, answer])),
});

function Where() {
  const at = useLocation();
  return <p data-testid="where">{`${at.pathname}${at.search}`}</p>;
}
function BookPage() {
  const navigate = useNavigate();
  return (
    <>
      <h1>Book page {useParams().id}</h1>
      <button type="button" onClick={() => navigate(-1)}>Back</button>
    </>
  );
}
function ComicPage() {
  return <h1>Comic page {useParams().id}</h1>;
}

function show(at, user = READER) {
  return render(
    <MemoryRouter initialEntries={['/elsewhere', at]} initialIndex={1}>
      <Routes>
        <Route path="/search" element={<><Search user={user} /><Where /><Link to="/search">Menu search</Link></>} />
        <Route path="/book/:id" element={<><BookPage /><Where /></>} />
        <Route path="/comics/series/:id" element={<><ComicPage /><Where /></>} />
        <Route path="/elsewhere" element={<h1>Where the link was</h1>} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('titles compared', () => {
  it('ignores case, accents, punctuation, apostrophes and a leading "The"', () => {
    expect(plainTitle('The Martian')).toBe(plainTitle('martian'));
    expect(plainTitle('Ender’s Game')).toBe(plainTitle("Enders Game"));
    expect(plainTitle('Pride & Prejudice')).toBe(plainTitle('Pride and Prejudice'));
    expect(plainTitle('Les Misérables')).toBe(plainTitle('LES MISERABLES'));
    expect(plainTitle('Dune: Messiah!')).toBe(plainTitle('Dune Messiah'));
    expect(plainTitle('Theodore Boone')).toBe('theodore boone');
    expect(plainTitle('Rama II')).not.toBe(plainTitle('Rama'));
  });
});

describe('the one strong match', () => {
  it('is the only result with that very title', () => {
    const r = found(audio('a', 'Artemis'), audio('f', 'Artemis Fowl'), audio('x', 'The Artemis Project'));
    expect(onlyMatch(r, 'artemis')).toBe('/book/a');
    expect(onlyMatch(r, 'The Artemis')).toBe('/book/a');
    expect(onlyMatch(r, 'Artem')).toBeNull();
    expect(onlyMatch(r, '   ')).toBeNull();
  });

  it('counts a title with its subtitle', () => {
    expect(onlyMatch(found(audio('d', 'Dune', { subtitle: 'Book One' })), 'Dune: Book One')).toBe('/book/d');
  });

  it('is none when the book is there twice, unless the link says which kind', () => {
    const r = found(audio('a', 'Artemis'), ebook('e', 'Artemis'));
    expect(onlyMatch(r, 'Artemis')).toBeNull();
    expect(onlyMatch(r, 'Artemis', 'audiobook')).toBe('/book/a');
    expect(onlyMatch(r, 'Artemis', 'ebook')).toBe('/book/e');
    expect(onlyMatch(r, 'Artemis', 'comic')).toBeNull();
  });

  it('takes comics too, and a comic link only takes comics', () => {
    const r = { ...found(ebook('e', 'Saga')), comics: [comic(7, 'Saga'), comic('order-x', 'Saga Deluxe')] };
    expect(onlyMatch(r, 'Saga')).toBeNull();
    expect(onlyMatch(r, 'Saga', 'comic')).toBe('/comics/series/7');
    expect(onlyMatch(r, 'Saga Deluxe')).toBe('/comics/series/order-x');
    expect(onlyMatch(r, 'Saga', 'ebook')).toBe('/book/e');
  });
});

describe('a link to the search', () => {
  it('fills the box and searches at once, then opens the one match in place of Search', async () => {
    const asked = server(libs({ lib: ['Rama+II', found(audio('r2', 'Rama II'), audio('r', 'Rendezvous with Rama'))] }));
    show('/search?q=Rama%20II');
    expect(screen.getByLabelText('Search')).toHaveValue('Rama II');
    expect(screen.getByTestId('spinner')).toBeInTheDocument();
    expect(screen.getByText('Searching for “Rama II”', { selector: 'p' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Book page r2' })).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/book/r2');
    expect(asked).toEqual(['/libraries', '/libraries/lib/search?q=Rama+II']);
  });

  it('leaves Search out of Back, so Back goes where the link was', async () => {
    server(libs({ lib: ['Rama+II', found(audio('r2', 'Rama II'))] }));
    show('/search?q=Rama%20II');
    await screen.findByRole('heading', { name: 'Book page r2' });
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    expect(screen.getByRole('heading', { name: 'Where the link was' })).toBeInTheDocument();
  });

  it('shows the results when several have the title', async () => {
    server(libs({ books: ['Artemis', found(audio('a', 'Artemis'))], ebooks: ['Artemis', found(ebook('e', 'Artemis'))] }));
    show('/search?q=Artemis');
    expect(await screen.findAllByRole('link', { name: /Artemis/ })).toHaveLength(2);
    expect(screen.getByTestId('where')).toHaveTextContent('/search?q=Artemis');
  });

  it('shows the results when none has that very title', async () => {
    server(libs({ lib: ['Rama', found(audio('r2', 'Rama II'))] }));
    show('/search?q=Rama');
    expect(await screen.findByRole('link', { name: /Rama II/ })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Book page/ })).not.toBeInTheDocument();
  });

  it('says so when nothing is found', async () => {
    server(libs({ lib: ['Nowhere', found()] }));
    show('/search?q=Nowhere');
    expect(await screen.findByText('Nothing found for “Nowhere”.')).toBeInTheDocument();
  });

  it('opens the audiobook for an audiobook link, the ebook for an ebook link', async () => {
    const both = libs({ books: ['Artemis', found(audio('a', 'Artemis'))], ebooks: ['Artemis', found(ebook('e', 'Artemis'))] });
    server(both);
    const { unmount } = show('/search?q=Artemis&kind=audiobook');
    expect(await screen.findByRole('heading', { name: 'Book page a' })).toBeInTheDocument();
    unmount();
    server(both);
    show('/search?q=Artemis&kind=ebook');
    expect(await screen.findByRole('heading', { name: 'Book page e' })).toBeInTheDocument();
  });

  it('ignores a kind it doesn’t know', async () => {
    server(libs({ lib: ['Artemis', found(audio('a', 'Artemis'))] }));
    show('/search?q=Artemis&kind=podcast');
    expect(await screen.findByRole('heading', { name: 'Book page a' })).toBeInTheDocument();
  });

  it('searches comics for someone who reads them, and opens a comic', async () => {
    const asked = server({
      ...libs({ lib: ['Saga', found()] }),
      '/comics/search?q=Saga': [comic(7, 'Saga')],
    });
    show('/search?q=Saga&kind=comic', COMIC_READER);
    expect(await screen.findByRole('heading', { name: 'Comic page 7' })).toBeInTheDocument();
    expect(asked).toContain('/comics/search?q=Saga');
  });

  it('shows comics among the results, and leaves them out when Kavita fails', async () => {
    server({ ...libs({ lib: ['Saga', found(ebook('e', 'Saga'))] }), '/comics/search?q=Saga': [comic(7, 'Saga')] });
    const { unmount } = show('/search?q=Saga', COMIC_READER);
    expect(await screen.findByRole('heading', { name: 'Comics' })).toBeInTheDocument();
    const links = screen.getAllByRole('link', { name: /Saga/ }).map((a) => a.getAttribute('href'));
    expect(links).toEqual(['/book/e', '/comics/series/7']);
    unmount();
    server(libs({ lib: ['Saga', found(ebook('e', 'Saga'))] })); // comic search answers 404
    show('/search?q=Saga', COMIC_READER);
    expect(await screen.findByRole('heading', { name: 'Book page e' })).toBeInTheDocument();
  });

  it('never asks for comics for someone who can’t read them', async () => {
    const asked = server(libs({ lib: ['Saga', found(ebook('e', 'Saga'))] }));
    show('/search?q=Saga');
    await screen.findByRole('heading', { name: 'Book page e' });
    expect(asked.some((p) => p.startsWith('/comics'))).toBe(false);
  });
});

describe('the address and the box', () => {
  it('keeps the address in step with what is typed, and searches once typing pauses', async () => {
    const asked = server(libs({ lib: ['rama', found(audio('r', 'Rama'))] }));
    show('/search');
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Search'), 'rama');
    expect(screen.getByTestId('where')).toHaveTextContent('/search?q=rama');
    // The words as typed, not each letter (r, ra, ram), and no book opens.
    expect(await screen.findByRole('link', { name: /Rama/ })).toBeInTheDocument();
    expect(asked).toEqual(['/libraries', '/libraries/lib/search?q=rama']);
    expect(screen.queryByRole('heading', { name: /Book page/ })).not.toBeInTheDocument();
    await user.clear(screen.getByLabelText('Search'));
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/search$/);
    expect(screen.queryByRole('link', { name: /Rama/ })).not.toBeInTheDocument();
  });

  it('forgets words typed just before the menu’s Search empties the box', async () => {
    const asked = server(libs({ lib: ['dune', found(audio('d', 'Dune'))] }));
    show('/search');
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Search'), 'dune');
    await user.click(screen.getByRole('link', { name: 'Menu search' }));
    await new Promise((done) => setTimeout(done, 500));
    expect(screen.getByLabelText('Search')).toHaveValue('');
    expect(asked).toEqual([]);
    expect(screen.queryByRole('link', { name: /Dune/ })).not.toBeInTheDocument();
  });

  it('waits for 2 letters before searching as you type; Enter searches one', async () => {
    const asked = server(libs({ lib: ['v', found(audio('v', 'V'))] }));
    show('/search');
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Search'), 'v');
    await new Promise((done) => setTimeout(done, 400));
    expect(asked).toEqual([]);
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('link', { name: /^V/ })).toBeInTheDocument();
    expect(asked).toEqual(['/libraries', '/libraries/lib/search?q=v']);
  });

  it('never opens a book by itself for typed words, even an exact title', async () => {
    server(libs({ lib: ['Rama', found(audio('r', 'Rama'))] }));
    show('/search');
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Search'), 'Rama{Enter}');
    expect(await screen.findByRole('link', { name: /Rama/ })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Book page/ })).not.toBeInTheDocument();
  });

  it('drops the link’s kind once something is typed', async () => {
    server(libs({ lib: ['Rama', found(audio('r2', 'Rama II'))] }));
    show('/search?q=Rama&kind=audiobook');
    await screen.findByRole('link', { name: /Rama II/ });
    await userEvent.type(screen.getByLabelText('Search'), ' II');
    expect(screen.getByTestId('where')).toHaveTextContent('/search?q=Rama+II');
  });

  it('coming Back to typed words shows their results again, without opening the book', async () => {
    server(libs({ lib: ['Rama', found(audio('r', 'Rama'))] }));
    show({ pathname: '/search', search: '?q=Rama', state: { typed: true } });
    expect(screen.getByLabelText('Search')).toHaveValue('Rama');
    expect(await screen.findByRole('link', { name: /Rama/ })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Book page/ })).not.toBeInTheDocument();
  });

  it('starts afresh from the menu’s Search', async () => {
    server(libs({ lib: ['Rama', found(audio('r2', 'Rama II'))] }));
    show('/search?q=Rama');
    await screen.findByRole('link', { name: /Rama II/ });
    await userEvent.click(screen.getByRole('link', { name: 'Menu search' }));
    expect(screen.getByLabelText('Search')).toHaveValue('');
    expect(screen.queryByRole('link', { name: /Rama II/ })).not.toBeInTheDocument();
  });
});

describe('inside the phone app', () => {
  it('keeps the words and the kind when the app’s page pass opens the search', () => {
    const history = { state: null, replaceState: vi.fn() };
    noteInApp({ search: '?q=Rama%20II&kind=audiobook&in_app=1&look=dark', pathname: '/search', hash: '' }, history);
    expect(history.replaceState).toHaveBeenCalledWith(null, '', '/search?q=Rama+II&kind=audiobook');
    window.sessionStorage.clear();
  });
});
