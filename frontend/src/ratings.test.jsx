import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import Ratings from './pages/Ratings.jsx';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

// Routes are matched on the path only (the list's query is checked apart).
function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const handler = routes[`${init.method || 'GET'} ${url.split('?')[0]}`];
    if (!handler) return reply(404, { detail: 'Not here.' });
    return typeof handler === 'function' ? handler(url, init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const RULES = {
  kavita: { 2: 'kids', 8: 'teen', 9: 'teen', 12: 'adult' },
  explicit: 'adult',
  google_mature: 'adult',
  music_explicit: 'teen',
  music_clean: 'kids',
  words: { kids: ['juvenile fiction'], teen: ['young adult'], adult: ['erotica'] },
};
const STANDARDS = {
  rules: RULES,
  unrated: { books: false, comics: false, music: false },
  kavita_names: { 2: 'Early Childhood', 8: 'Teen', 9: 'MA15+', 12: 'R18+' },
  google_connected: false,
  ready: ['book'],
  lookups: { running: false, last_run: 0, last_counts: {} },
};
const ARMADA = {
  ref: 'li-armada',
  title: 'Armada',
  author: 'Ernest Cline',
  cover: null,
  rating: 'adult',
  by_hand: false,
  from_sources: 'adult',
  disagree: true,
  set_by: null,
  sources: [
    { source: 'abs_explicit', name: 'Audiobookshelf explicit flag', said: 'Explicit', rating: 'adult' },
    { source: 'abs_words', name: 'Audiobookshelf genres and tags', said: 'Young Adult', rating: 'teen' },
  ],
};
const PHM = { ...ARMADA, ref: 'li-phm', title: 'Project Hail Mary', rating: null, from_sources: null, disagree: false, sources: [] };
const COUNTS = { all: 2, disagree: 1, unrated: 1, by_hand: 0, kids: 0, teen: 0, adult: 1 };
const page = (items) => ({ items, page: 1, pages: 1, total: items.length, counts: COUNTS });

function renderRatings() {
  return render(
    <MemoryRouter>
      <Ratings />
    </MemoryRouter>,
  );
}

describe('the Ratings page', () => {
  it('shows each title, what each source says and the rating chosen', async () => {
    mockFetch({ 'GET /api/admin/ratings/standards': STANDARDS, 'GET /api/admin/ratings': page([ARMADA, PHM]) });
    renderRatings();
    const list = await screen.findByRole('list', { name: 'Titles' });
    const armada = within(list).getByText('Armada').closest('li');
    expect(within(armada).getByText('Adult', { selector: 'span' })).toBeInTheDocument();
    expect(within(armada).getByText('Sources disagree')).toBeInTheDocument();
    expect(armada).toHaveTextContent('Audiobookshelf genres and tags: Young Adult → Teen');
    const phm = within(list).getByText('Project Hail Mary').closest('li');
    expect(within(phm).getByText('Unrated')).toBeInTheDocument();
    expect(within(phm).getByText('No source has said anything yet.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sources disagree (1)' })).toBeInTheDocument();
    // Comics show once Kavita is connected.
    expect(screen.queryByRole('button', { name: 'Comics' })).not.toBeInTheDocument();
  });

  it('filters, and sets one title or many by hand', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/ratings/standards': STANDARDS,
      'GET /api/admin/ratings': (url) => reply(200, page(url.includes('show=disagree') ? [ARMADA] : [ARMADA, PHM])),
      'PUT /api/admin/ratings': (url, init) => reply(200, { changed: JSON.parse(init.body).items.length }),
    });
    renderRatings();
    const user = userEvent.setup();
    await screen.findByRole('list', { name: 'Titles' });
    await user.click(screen.getByRole('button', { name: 'Sources disagree (1)' }));
    expect(fetchMock.mock.calls.some(([u]) => u.includes('show=disagree'))).toBe(true);
    const list = await screen.findByRole('list', { name: 'Titles' });
    expect(within(list).queryByText('Project Hail Mary')).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Rating'), 'teen');
    expect(await screen.findByText('Set 1 title to Teen.')).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([u, init = {}]) => u === '/api/admin/ratings' && init.method === 'PUT');
    expect(JSON.parse(put[1].body)).toEqual({ kind: 'book', items: [{ ref: 'li-armada', title: 'Armada' }], rating: 'teen' });

    await user.click(screen.getByRole('button', { name: 'All (2)' }));
    await screen.findByText('Project Hail Mary');
    await user.click(screen.getByLabelText('Pick all on this page'));
    await user.selectOptions(screen.getByLabelText('Set 2 picked to'), 'kids');
    await user.click(screen.getByRole('button', { name: 'Set' }));
    expect(await screen.findByText('Set 2 titles to Kids.')).toBeInTheDocument();
  });

  it('saves the standards', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/ratings/standards': STANDARDS,
      'GET /api/admin/ratings': page([]),
      'PUT /api/admin/ratings/standards': (url, init) => reply(200, { ...STANDARDS, ...JSON.parse(init.body) }),
    });
    renderRatings();
    const user = userEvent.setup();
    await user.click(await screen.findByText('Standards: how titles are rated'));
    await user.click(screen.getByLabelText('Show unrated books to people with a highest rating'));
    await user.selectOptions(screen.getByLabelText('MA15+'), 'adult');
    await user.click(screen.getByRole('button', { name: 'Save the standards' }));
    expect(await screen.findByText(/Every title is rated again/)).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([u, init = {}]) => u === '/api/admin/ratings/standards' && init.method === 'PUT');
    const body = JSON.parse(put[1].body);
    expect(body.unrated).toEqual({ books: true, comics: false, music: false });
    expect(body.rules.kavita['9']).toBe('adult');
    expect(screen.getByText(/Google Books key/)).toBeInTheDocument();
  });
});
