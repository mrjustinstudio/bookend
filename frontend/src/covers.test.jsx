import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import App from './App.jsx';
import { inOrder, pairUp } from './pages/CoverSet.jsx';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}
function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const handler = routes[`${init.method || 'GET'} ${url}`];
    if (!handler) return reply(404, { detail: `no mock for ${init.method || 'GET'} ${url}` });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const kid = { id: 2, username: 'kid', type: 'user', is_admin: false, can_download: false, sees_comics: false };
const book = { id: 'b1', title: 'Project Hail Mary', author: 'Andy Weir', cover: '/api/items/b1/cover?v=1' };
const picture = (id, extra = {}) => ({ id, picture: `/api/pictures/${id}`, width: 300, height: 300, yours: false, can_remove: false, ...extra });
const A = 'a'.repeat(32);
const B = 'b'.repeat(32);

describe('Choose my cover', () => {
  it('chooses from the gallery, uploads, and goes back to the usual cover', async () => {
    let gallery = { target: 'abs:b1', chosen: null, everyone: null, can_choose_for_everyone: false,
      pictures: [picture(A), picture(B, { yours: true, can_remove: true })] };
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/items/b1': book,
      'GET /api/pictures?target=abs%3Ab1': () => reply(200, gallery),
      'PUT /api/pictures/choice': (init) => {
        gallery = { ...gallery, chosen: JSON.parse(init.body).picture_id };
        return reply(200, { ok: true });
      },
      'POST /api/pictures?target=abs%3Ab1&choose=true': () => reply(200, { id: B, picture: `/api/pictures/${B}`, chosen: true }),
    });
    render(<MemoryRouter initialEntries={['/cover/abs/b1']}><App /></MemoryRouter>);
    expect(await screen.findByRole('heading', { name: 'Choose my cover' })).toBeInTheDocument();
    expect(await screen.findByText(/Only you see the cover you choose/)).toBeInTheDocument();
    expect(screen.getByText('Your picture')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /Take down/ })).toHaveLength(1); // only the kid's own
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Use picture 1' }));
    expect(await screen.findByText('Cover changed.')).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([u, i]) => u === '/api/pictures/choice' && i.method === 'PUT');
    expect(JSON.parse(put[1].body)).toEqual({ target: 'abs:b1', picture_id: A, everyone: false });
    expect(screen.getByRole('button', { name: 'Picture 1, in use' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Use the usual cover' }));
    expect(await screen.findByText('Back to the usual cover.')).toBeInTheDocument();
    const file = new File(['x'], 'cover.png', { type: 'image/png' });
    await user.upload(screen.getByLabelText('Upload a picture'), file);
    expect(await screen.findByText('Picture added and chosen.')).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([u, i]) => u.startsWith('/api/pictures?target') && i.method === 'POST');
    expect(post[1].body).toBe(file);
    expect(screen.getByRole('heading', { name: 'Find a cover' })).toBeInTheDocument();
  });

  it('asks in its own dialog before taking a picture down', async () => {
    const gallery = { target: 'abs:b1', chosen: null, everyone: null, can_choose_for_everyone: false,
      pictures: [picture(B, { yours: true, can_remove: true })] };
    const fetchMock = mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/items/b1': book,
      'GET /api/pictures?target=abs%3Ab1': () => reply(200, gallery),
      [`DELETE /api/pictures/${B}`]: { ok: true },
    });
    const browserAsk = vi.fn(() => true);
    vi.stubGlobal('confirm', browserAsk);
    render(<MemoryRouter initialEntries={['/cover/abs/b1']}><App /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Take down picture 1' }));
    expect(screen.getByRole('alertdialog', { name: 'Take this picture down?' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(fetchMock.mock.calls.some(([, i]) => i && i.method === 'DELETE')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Take down picture 1' }));
    await user.click(screen.getByRole('button', { name: 'Take down' }));
    expect(await screen.findByText('Picture taken down.')).toBeInTheDocument();
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(browserAsk).not.toHaveBeenCalled();
  });
});

describe('Use a cover set', () => {
  it('sorts files by number and matches them to the books in order', () => {
    const files = [{ name: '10.jpg' }, { name: '2.jpg' }, { name: '1.jpg' }];
    expect(inOrder(files).map((f) => f.name)).toEqual(['1.jpg', '2.jpg', '10.jpg']);
    expect(pairUp([{ id: 'x' }, { id: 'y' }], [{ name: '1.jpg' }]).map((p) => p.file && p.file.name)).toEqual(['1.jpg', null]);
  });

  it('puts each picture on its book', async () => {
    const series = {
      name: 'Rama',
      items: [
        { id: 'r1', title: 'Rendezvous with Rama', cover: null },
        { id: 'r2', title: 'Rama II', cover: null },
      ],
    };
    const posted = [];
    mockFetch({
      'GET /api/auth/status': { user: kid },
      'GET /api/libraries/lib/series/s1': series,
      'POST /api/pictures?target=abs%3Ar1&choose=true': (init) => {
        posted.push(['r1', init.body.name]);
        return reply(200, { id: A });
      },
      'POST /api/pictures?target=abs%3Ar2&choose=true': (init) => {
        posted.push(['r2', init.body.name]);
        return reply(200, { id: B });
      },
    });
    render(<MemoryRouter initialEntries={['/cover-set/series/lib/s1']}><App /></MemoryRouter>);
    expect(await screen.findByRole('heading', { name: 'Use a cover set' })).toBeInTheDocument();
    const user = userEvent.setup();
    await user.upload(screen.getByLabelText('Pick pictures'), [
      new File(['b'], 'rama-2.jpg', { type: 'image/jpeg' }),
      new File(['a'], 'rama-1.jpg', { type: 'image/jpeg' }),
      new File(['c'], 'rama-3.jpg', { type: 'image/jpeg' }),
    ]);
    expect(screen.getByText('1 more pictures than books: the last ones are left out.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Use these 2 covers' }));
    expect(await screen.findByText('2 of 2 covers changed.')).toBeInTheDocument();
    expect(posted).toEqual([['r1', 'rama-1.jpg'], ['r2', 'rama-2.jpg']]);
  });
});
