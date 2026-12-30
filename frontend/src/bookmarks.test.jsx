import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AudioBookmarks, ReaderBookmarks } from './components/Bookmarks.jsx';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const key = `${init.method || 'GET'} ${url}`;
    const handler = routes[key];
    if (!handler) return reply(404, { detail: `no mock for ${key}` });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const sent = (fetch, key) => {
  const call = fetch.mock.calls.find(([url, init = {}]) => `${init.method || 'GET'} ${url}` === key);
  return call && call[1].body ? JSON.parse(call[1].body) : null;
};

afterEach(() => vi.unstubAllGlobals());

describe('audiobook bookmarks', () => {
  const base = '/api/items/book-1/bookmarks/audio';
  const one = { time: 754.5, note: 'The storm starts', created_at: 1 };

  it('bookmarks the time playing, with the chapter as the note unless one is typed', async () => {
    const fetch = mockFetch({
      [`GET ${base}`]: { bookmarks: [] },
      [`POST ${base}`]: (init) => reply(200, { bookmarks: [{ ...JSON.parse(init.body), created_at: 2 }] }),
    });
    render(<AudioBookmarks itemId="book-1" time={125} chapterTitle="Chapter 3" onJump={() => {}} />);
    await userEvent.click(screen.getByText(/^Bookmarks/));
    expect(await screen.findByText(/No bookmarks yet\. They show in Audiobookshelf’s own apps too\./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Bookmark 2:05' }));
    expect(sent(fetch, `POST ${base}`)).toEqual({ time: 125, note: 'Chapter 3' });
    const list = await screen.findByRole('list', { name: 'Bookmarks' });
    expect(list).toHaveTextContent('2:05Chapter 3');
    expect(screen.getByText('Bookmarks (1)')).toBeInTheDocument();
  });

  it('jumps to a bookmark, changes its note and removes it after asking', async () => {
    const onJump = vi.fn();
    const fetch = mockFetch({
      [`GET ${base}`]: { bookmarks: [one] },
      [`PUT ${base}`]: (init) => reply(200, { bookmarks: [{ ...one, note: JSON.parse(init.body).note }] }),
      [`DELETE ${base}?time=754.5`]: { bookmarks: [] },
    });
    render(<AudioBookmarks itemId="book-1" time={0} chapterTitle="Opening" onJump={onJump} />);
    await userEvent.click(screen.getByText(/^Bookmarks/));
    await userEvent.click(await screen.findByRole('button', { name: 'Go to 12:34' }));
    expect(onJump).toHaveBeenCalledWith(754.5);

    await userEvent.click(screen.getByRole('button', { name: 'Edit the note at 12:34' }));
    const note = screen.getByLabelText('Note at 12:34');
    await userEvent.clear(note);
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled(); // Audiobookshelf needs words
    await userEvent.type(note, 'Lightning');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Lightning')).toBeInTheDocument();
    expect(sent(fetch, `PUT ${base}`)).toEqual({ time: 754.5, note: 'Lightning' });

    await userEvent.click(screen.getByRole('button', { name: 'Remove the bookmark at 12:34' }));
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove' }));
    expect(await screen.findByText(/No bookmarks yet/)).toBeInTheDocument();
  });

  it('says why when Audiobookshelf turns a bookmark down', async () => {
    mockFetch({
      [`GET ${base}`]: { bookmarks: [] },
      [`POST ${base}`]: () => reply(502, { detail: 'Audiobookshelf didn’t answer.' }),
    });
    render(<AudioBookmarks itemId="book-1" time={5} chapterTitle="" onJump={() => {}} />);
    await userEvent.click(screen.getByText(/^Bookmarks/));
    await userEvent.type(await screen.findByRole('textbox'), 'Mine');
    await userEvent.click(screen.getByRole('button', { name: 'Bookmark 0:05' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Audiobookshelf didn’t answer.');
    expect(screen.getByRole('textbox')).toHaveValue('Mine'); // kept, to try again
  });
});

describe('ebook bookmarks', () => {
  const base = '/api/items/book-2/bookmarks/ebook';
  const place = { location: 'epubcfi(/6/8!/4/2)', fraction: 0.25, label: 'Chapter 2' };
  const kept = { id: 7, ...place, note: 'Quote this', created_at: 1, updated_at: 1 };

  it('bookmarks the page with an optional note, and marks a bookmarked page', async () => {
    const fetch = mockFetch({
      [`GET ${base}`]: { bookmarks: [] },
      [`POST ${base}`]: (init) => reply(200, { bookmarks: [{ id: 8, ...JSON.parse(init.body), created_at: 1, updated_at: 1 }] }),
    });
    render(<ReaderBookmarks itemId="book-2" place={place} onJump={() => {}} />);
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks' }));
    expect(await screen.findByText('No bookmarks in this book yet.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Bookmark this page' }));
    expect(sent(fetch, `POST ${base}`)).toEqual({ ...place, note: '' });
    expect(await screen.findByRole('list', { name: 'Bookmarks in this book' })).toHaveTextContent('Chapter 2, 25%No note');
    expect(screen.getByRole('button', { name: 'Bookmarks (this page is bookmarked)' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save note' })).toBeInTheDocument();
  });

  it('goes to a bookmark and closes the panel', async () => {
    const onJump = vi.fn();
    mockFetch({ [`GET ${base}`]: { bookmarks: [kept] } });
    render(<ReaderBookmarks itemId="book-2" place={{ location: 'epubcfi(/6/2)', fraction: 0, label: '' }} onJump={onJump} />);
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Go to Chapter 2, 25%' }));
    expect(onJump).toHaveBeenCalledWith(kept);
    expect(screen.queryByRole('group', { name: 'Bookmarks' })).not.toBeInTheDocument();
  });

  it('changes and removes ebook bookmarks', async () => {
    const fetch = mockFetch({
      [`GET ${base}`]: { bookmarks: [kept] },
      [`PUT ${base}/7`]: (init) => reply(200, { bookmarks: [{ ...kept, note: JSON.parse(init.body).note }] }),
      [`DELETE ${base}/7`]: { bookmarks: [] },
    });
    render(<ReaderBookmarks itemId="book-2" place={place} onJump={() => {}} />);
    await userEvent.click(screen.getByRole('button', { name: /Bookmarks/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Edit the note at Chapter 2, 25%' }));
    const note = screen.getByLabelText('Note at Chapter 2, 25%');
    await userEvent.clear(note);
    await userEvent.click(screen.getByRole('button', { name: 'Save' })); // an empty note is fine for ebooks
    expect(sent(fetch, `PUT ${base}/7`)).toEqual({ note: '' });
    await userEvent.click(await screen.findByRole('button', { name: 'Remove the bookmark at Chapter 2, 25%' }));
    await userEvent.click(screen.getByRole('button', { name: 'Remove' }));
    expect(await screen.findByText('No bookmarks in this book yet.')).toBeInTheDocument();
  });

  it('asks for a page turn before there is a place to bookmark', async () => {
    mockFetch({ [`GET ${base}`]: { bookmarks: [] } });
    render(<ReaderBookmarks itemId="book-2" place={null} onJump={() => {}} />);
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks' }));
    expect(screen.getByText('Turn a page first, then bookmark it.')).toBeInTheDocument();
  });
});
