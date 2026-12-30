import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import MoreMenu from './components/MoreMenu.jsx';
import Book from './pages/Book.jsx';
import { PlayerProvider } from './player/PlayerContext.jsx';
import { moreItems } from './testMenu.js';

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

afterEach(() => vi.unstubAllGlobals());

describe('the "…" menu', () => {
  const renderMenu = (onPick = () => {}) =>
    render(
      <MemoryRouter>
        <button type="button">Somewhere else</button>
        <MoreMenu items={[
          { label: 'First', onSelect: () => onPick('First') },
          false,
          { label: 'A page', to: '/somewhere' },
          { heading: 'Admin' },
          { label: 'Busy', onSelect: () => onPick('Busy'), disabled: true },
          { label: 'Last', onSelect: () => onPick('Last') },
        ]} />
      </MemoryRouter>,
    );

  it('opens on its first item and moves with the arrow keys', async () => {
    renderMenu();
    const user = userEvent.setup();
    const button = screen.getByRole('button', { name: 'More actions' });
    expect(button).toHaveAttribute('aria-haspopup', 'menu');
    expect(button).toHaveAttribute('aria-expanded', 'false');
    await user.click(button);
    expect(button).toHaveAttribute('aria-expanded', 'true');
    const menu = screen.getByRole('menu', { name: 'More actions' });
    // Falsy entries are left out; a heading starts a group and isn't an item.
    expect(within(menu).getAllByRole('menuitem').map((m) => m.textContent)).toEqual(['First', 'A page', 'Busy', 'Last']);
    expect(within(menu).getByText('Admin')).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'First' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'A page' })).toHaveFocus();
    // A disabled item is stepped over.
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Last' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'First' })).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('menuitem', { name: 'Last' })).toHaveFocus();
    await user.keyboard('{Home}');
    expect(screen.getByRole('menuitem', { name: 'First' })).toHaveFocus();
    await user.keyboard('{End}');
    expect(screen.getByRole('menuitem', { name: 'Last' })).toHaveFocus();
  });

  it('closes on Esc and gives focus back to its button', async () => {
    renderMenu();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'More actions' }));
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'More actions' })).toHaveFocus();
  });

  it('closes when Tab leaves it', async () => {
    renderMenu();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'More actions' }));
    await user.tab();
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes on a click outside', async () => {
    renderMenu();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'More actions' }));
    await user.click(screen.getByRole('button', { name: 'Somewhere else' }));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('does what was picked, closes, and focuses its button', async () => {
    const onPick = vi.fn();
    renderMenu(onPick);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'More actions' }));
    await user.click(screen.getByRole('menuitem', { name: 'Last' }));
    expect(onPick).toHaveBeenCalledWith('Last');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'More actions' })).toHaveFocus();
  });

  it('stays on screen: right edges lined up, moved back from the window’s edge', async () => {
    renderMenu();
    const user = userEvent.setup();
    const button = screen.getByRole('button', { name: 'More actions' });
    const at = (left, right) => vi.spyOn(button, 'getBoundingClientRect').mockReturnValue({ left, right, top: 0, bottom: 44, width: right - left, height: 44 });
    vi.stubGlobal('innerWidth', 1440);
    at(917, 961);
    await user.click(button);
    // A wide window: the menu's right edge lines up with the button's.
    expect(screen.getByRole('menu')).toHaveStyle({ left: '-196px', width: '240px' });
    await user.keyboard('{Escape}');
    // A phone, with "…" in the middle: lined up, it would start off screen.
    vi.stubGlobal('innerWidth', 375);
    at(195, 239);
    await user.click(button);
    expect(screen.getByRole('menu')).toHaveStyle({ left: '-187px', width: '240px' });
    await user.keyboard('{Escape}');
    // A very small window: narrower, with room at both edges.
    vi.stubGlobal('innerWidth', 200);
    at(100, 144);
    await user.click(button);
    expect(screen.getByRole('menu')).toHaveStyle({ left: '-92px', width: '184px' });
  });

  it('isn’t there when it would be empty', () => {
    render(<MemoryRouter><MoreMenu items={[false, { heading: 'Admin' }]} /></MemoryRouter>);
    expect(screen.queryByRole('button', { name: 'More actions' })).not.toBeInTheDocument();
  });
});

describe('the book page’s actions', () => {
  const BOOK = {
    id: 'item-both', library_id: 'lib-audio', title: 'A Made-up Book', subtitle: null, authors: [], narrators: [],
    series_list: [], duration: 3600, has_audio: true, ebook: { format: 'epub', readable: true, size: 1000 },
    published_year: null, progress: null, description: null, chapters: [], cover: null,
  };
  const renderBook = (user) =>
    render(
      <MemoryRouter initialEntries={['/book/item-both']}>
        <PlayerProvider>
          <Routes><Route path="/book/:id" element={<Book user={user} />} /></Routes>
        </PlayerProvider>
      </MemoryRouter>,
    );

  it('are one row: the main action, three quiet buttons, then "…"', async () => {
    mockFetch({ 'GET /api/items/item-both': BOOK });
    renderBook({ is_admin: false, can_download: false });
    await screen.findByRole('heading', { name: 'A Made-up Book' });
    const names = [...screen.getByTestId('book-actions').querySelectorAll('button, a')]
      .map((b) => b.getAttribute('aria-label') || b.textContent);
    expect(names).toEqual(['Play', 'Read', 'Mark finished', 'Add to a collection', 'More actions']);
    expect(await moreItems()).toEqual(['Choose my cover', 'Report a problem']);
  });

  it('give admins their tools in the menu, under Admin', async () => {
    mockFetch({ 'GET /api/items/item-both': BOOK });
    renderBook({ is_admin: true, can_download: false });
    await screen.findByRole('heading', { name: 'A Made-up Book' });
    expect(await moreItems()).toEqual(['Choose my cover', 'Report a problem', 'Fix this book', 'Match now', 'Find chapters']);
    expect(within(screen.getByRole('menu')).getByText('Admin')).toBeInTheDocument();
  });

  it('put Send to Kindle in the menu when the server can send', async () => {
    mockFetch({
      'GET /api/items/item-both': BOOK,
      'GET /api/me/kindle': { ready: true, address: 'reader@kindle.example', sender: 'books@example.test', formats: ['epub', 'pdf'], max_mb: 50 },
    });
    renderBook({ is_admin: false, can_download: true });
    await screen.findByRole('heading', { name: 'A Made-up Book' });
    await waitFor(async () => {
      expect(await moreItems()).toContain('Send to Kindle');
    });
  });
});
