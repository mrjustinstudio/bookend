import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import MoveOver, { MoveOverCard, MoveOverSettings, changeText } from './pages/MoveOver.jsx';

// Made-up books and people only.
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

const sent = (fn, call) => JSON.parse(fn.mock.calls.find(([url, init]) => `${init && init.method} ${url}` === call)[1].body);

const FOUND = {
  token: 'made-up-token-123',
  found: 6,
  nothing: 1,
  same: 1,
  rows: [
    {
      key: '101', title: 'The Glass Orchard', author: 'Mara Quill', how: 'isbn', sure: true,
      matches: [{ item_id: 'item-1', title: 'The Glass Orchard', author: 'Mara Quill', library: 'Audiobooks' }],
      changes: [{ what: 'place', kind: 'audio', item_id: 'item-1', seconds: 3725, near: false, fraction: 0.3 }],
      kept: [], left: [],
    },
    {
      key: '102', title: 'Salt Roads', author: 'Ivo Brand', how: 'title', sure: true,
      matches: [{ item_id: 'item-2', title: 'Salt Roads', author: 'Ivo Brand', library: 'Ebooks' }],
      changes: [{ what: 'finished', item_id: 'item-2' }, { what: 'shelf', name: 'Favourites', item_id: 'item-2' }],
      kept: [], left: [{ what: 'Your rating (4)', why: 'Bookend has no ratings of your own' }],
    },
  ],
  choose: [
    {
      key: '103', title: 'The Lantern Tide', author: 'Someone Else', how: 'similar', sure: false,
      matches: [{ item_id: 'item-3', title: 'The Lantern Tide', author: 'Pell Arden', library: 'Audiobooks' }],
      changes: [], kept: [], left: [],
    },
  ],
  missing: [{ key: '104', title: 'A Book Bookend Lacks', author: 'Nobody Real', matches: [], changes: [], kept: [], left: [] }],
};
const RUN = {
  id: 7, source: 'booklore', created_at: Date.UTC(2026, 11, 29), undone_at: null,
  summary: { books: 2, finished: 1, places: 2, shelves: 1, bookmarks: 0, left: 2 },
  left: [
    { title: 'A Book Bookend Lacks', author: 'Nobody Real', what: 'Everything', why: 'Not found in your library' },
    { title: 'Salt Roads', author: 'Ivo Brand', what: 'Your rating (4)', why: 'Bookend has no ratings of your own' },
  ],
};

const page = (user = { is_admin: false }) => render(<MemoryRouter><MoveOver user={user} /></MemoryRouter>);

describe('changes in words', () => {
  it('says each kind of change plainly', () => {
    expect(changeText({ what: 'finished' })).toBe('Marked finished');
    expect(changeText({ what: 'shelf', name: 'Road trip' })).toBe('In your collection “Road trip”');
    expect(changeText({ what: 'place', kind: 'audio', seconds: 3725, near: true })).toBe('Place: 1:02:05 in (about)');
    expect(changeText({ what: 'place', kind: 'pdf', location: '12' })).toBe('Place: page 12');
    expect(changeText({ what: 'place', kind: 'ebook', fraction: 0.432, near: true })).toBe(
      'Place: 43% in (the book opens at the start)',
    );
    expect(changeText({ what: 'bookmark', kind: 'pdf', title: '', note: '', location: '5' })).toBe('Bookmark on page 5');
    // An ebook bookmark's place is a long marker: never shown.
    expect(changeText({ what: 'bookmark', kind: 'ebook', title: '', note: '', location: 'epubcfi(/6/4!/4/2/1:0)' })).toBe('Bookmark');
    expect(changeText({ what: 'bookmark', kind: 'audio', title: '', note: '', seconds: 75 })).toBe('Bookmark at 1:15');
  });
});

describe('moving over from BookLore', () => {
  it('signs in, shows what would come, and brings over what was chosen', async () => {
    const fetchMock = mockFetch({
      'GET /api/move-over': { booklore: { ready: true }, last: null },
      'POST /api/move-over/booklore/look': FOUND,
      'POST /api/move-over/booklore/bring': RUN,
      'POST /api/move-over/runs/7/undo': { undone: true, kept: 0 },
    });
    page();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('BookLore user name'), 'robin');
    await user.type(screen.getByLabelText('BookLore password'), 'made-up password');
    await user.click(screen.getByRole('button', { name: 'Look at my books' }));
    expect(sent(fetchMock, 'POST /api/move-over/booklore/look')).toEqual({ username: 'robin', password: 'made-up password' });

    // The preview: nothing saved yet.
    expect(await screen.findByText(/BookLore has 6 books of yours/)).toBeInTheDocument();
    const coming = screen.getByRole('list', { name: 'Ready to come across' });
    expect(within(coming).getByText('Place: 1:02:05 in')).toBeInTheDocument();
    expect(within(coming).getByText('In your collection “Favourites”')).toBeInTheDocument();
    expect(within(coming).getByText(/Won’t come: your rating \(4\)/)).toBeInTheDocument();
    expect(screen.getByText('A Book Bookend Lacks')).toBeInTheDocument();

    // Leave one out, and pick the unsure one.
    await user.click(screen.getByLabelText('Bring over Salt Roads'));
    await user.click(screen.getByRole('radio', { name: /The Lantern Tide · Pell Arden/ }));
    await user.click(screen.getByRole('button', { name: 'Bring it over' }));
    expect(sent(fetchMock, 'POST /api/move-over/booklore/bring')).toEqual({
      token: 'made-up-token-123', skip: ['102'], picked: { 103: 'item-3' },
    });

    // Afterwards: what came, what didn't (to save), and Undo.
    expect(await screen.findByText(/2 books came across: 1 marked finished, 2 places/)).toBeInTheDocument();
    const left = screen.getByRole('list', { name: 'What didn’t come across' });
    expect(within(left).getByText('Everything: Not found in your library.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Save the list (CSV)' })).toHaveAttribute('href', '/api/move-over/runs/7/left.csv');
    await user.click(screen.getByRole('button', { name: 'Undo the move-over' }));
    await user.click(within(screen.getByRole('alertdialog', { name: 'Undo the move-over?' })).getByRole('button', { name: 'Undo' }));
    expect(await screen.findByText('Undone')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url, init]) => url === '/api/move-over/runs/7/undo' && init.method === 'POST')).toBe(true);
  });

  it('shows comics found in Kavita, and says when Kavita didn’t answer', async () => {
    const comic = {
      key: '201', title: 'Lantern Tide 3', author: 'Pell Arden', how: 'issue', sure: true,
      matches: [{ item_id: 'kavita-4003', title: 'Lantern Tide: #3', author: '', library: 'Comics', source: 'kavita' }],
      changes: [{ what: 'place', kind: 'comic', item_id: 'kavita-4003', location: '10', fraction: 0.4 }],
      kept: [], left: [{ what: 'A bookmark in the comic file', why: 'Bookend doesn’t keep bookmarks in comics' }],
    };
    mockFetch({
      'GET /api/move-over': { booklore: { ready: true }, last: null },
      'POST /api/move-over/booklore/look': { ...FOUND, rows: [comic], choose: [], comics_unreachable: true },
    });
    page();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('BookLore user name'), 'robin');
    await user.type(screen.getByLabelText('BookLore password'), 'made-up password');
    await user.click(screen.getByRole('button', { name: 'Look at my books' }));
    const coming = await screen.findByRole('list', { name: 'Ready to come across' });
    expect(within(coming).getByText('Found by its series and issue number: “Lantern Tide: #3” in Bookend')).toBeInTheDocument();
    expect(within(coming).getByText('Place: page 10')).toBeInTheDocument();
    expect(within(coming).getByText(/Won’t come: a bookmark in the comic file\. Bookend doesn’t keep bookmarks in comics\./)).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Kavita didn’t answer, so your comics weren’t looked for in it.');
  });

  it('says when some of an undo has to wait, and that books past the limit are listed', async () => {
    mockFetch({
      'GET /api/move-over': { booklore: { ready: true }, last: null },
      'POST /api/move-over/booklore/look': { ...FOUND, too_many: 3 },
      'POST /api/move-over/booklore/bring': RUN,
      'POST /api/move-over/runs/7/undo': { undone: false, kept: 1, failed: 2 },
    });
    page();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('BookLore user name'), 'robin');
    await user.type(screen.getByLabelText('BookLore password'), 'made-up password');
    await user.click(screen.getByRole('button', { name: 'Look at my books' }));
    expect(await screen.findByText(/3 more books were past what Bookend reads at once/)).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: /The Lantern Tide · Pell Arden/ }));
    await user.click(screen.getByRole('button', { name: 'Bring it over' }));
    await user.click(await screen.findByRole('button', { name: 'Undo the move-over' }));
    await user.click(within(screen.getByRole('alertdialog', { name: 'Undo the move-over?' })).getByRole('button', { name: 'Undo' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      '2 things couldn’t be put back. Try Undo again in a moment. 1 book you’ve read in Bookend since kept the newer place.',
    );
    expect(screen.queryByText('Undone')).toBeNull();
    expect(screen.getByRole('button', { name: 'Undo the move-over' })).toBeInTheDocument();
  });

  it('says plainly when BookLore turns the password down', async () => {
    mockFetch({
      'GET /api/move-over': { booklore: { ready: true }, last: null },
      'POST /api/move-over/booklore/look': () => reply(400, { detail: 'BookLore didn’t accept that user name and password.' }),
    });
    page();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('BookLore user name'), 'robin');
    await user.type(screen.getByLabelText('BookLore password'), 'wrong');
    await user.click(screen.getByRole('button', { name: 'Look at my books' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('didn’t accept that user name and password');
  });

  it('says an admin turns it on, and shows admins where', async () => {
    mockFetch({ 'GET /api/move-over': { booklore: { ready: false }, last: null } });
    page({ is_admin: true });
    expect(await screen.findByText(/An admin sets where BookLore is, on Users/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open Users' })).toHaveAttribute('href', '/users');
  });

  it('shows the last move-over first, with a way to look again', async () => {
    mockFetch({ 'GET /api/move-over': { booklore: { ready: true }, last: { ...RUN, undone_at: 5 } } });
    page();
    expect(await screen.findByText('Undone')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Undo the move-over' })).toBeNull();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Look at BookLore again' }));
    expect(screen.getByLabelText('BookLore user name')).toBeInTheDocument();
  });
});

describe('the cards', () => {
  it('shows on My account only once it is on or was used', async () => {
    mockFetch({ 'GET /api/move-over': { booklore: { ready: false }, last: null } });
    const { container } = render(<MemoryRouter><MoveOverCard /></MemoryRouter>);
    await new Promise((r) => setTimeout(r, 0));
    expect(container).toBeEmptyDOMElement();
  });

  it('lets an admin set where BookLore is', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/move-over': { booklore_address: '' },
      'PUT /api/admin/move-over': { booklore_address: 'http://192.168.1.20:6060' },
    });
    render(<MoveOverSettings />);
    const user = userEvent.setup();
    expect(await screen.findByText('Off')).toBeInTheDocument();
    await user.type(screen.getByLabelText('BookLore address'), 'http://192.168.1.20:6060/');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('On')).toBeInTheDocument();
    expect(sent(fetchMock, 'PUT /api/admin/move-over')).toEqual({ address: 'http://192.168.1.20:6060/' });
  });
});
