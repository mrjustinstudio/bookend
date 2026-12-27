import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import Reader from './pages/Reader.jsx';
import { READER_DEFAULTS } from './reader/settings.js';
import { bookStyles, layoutAttributes, loadFoliate, pdfPlace, startAt } from './reader/foliate.js';
import { LIMITS, openProblem, sizeInWords, withLimit } from './reader/opening.js';
import { inApp, noteInApp } from './inApp.js';
import { CUSTOM_KEY, PRESETS, presetFor, readCustom } from './reader/presets.js';

vi.mock('./reader/foliate.js', async (importOriginal) => ({
  ...(await importOriginal()),
  loadFoliate: vi.fn(async () => {}),
}));

// A stand-in for foliate's <foliate-view>, enough to drive the page.
// `trouble` makes it misbehave the ways a real book can.
const opened = [];
let trouble = null;
const SAVED_LIMITS = { ...LIMITS };
afterEach(() => {
  trouble = null;
  Object.assign(LIMITS, SAVED_LIMITS);
  window.sessionStorage.clear();
});
beforeAll(() => {
  class FakeView extends HTMLElement {
    constructor() {
      super();
      this.renderer = Object.assign(new EventTarget(), {
        attrs: {},
        styles: '',
        setAttribute(name, value) {
          this.attrs[name] = value;
        },
        setStyles(css) {
          this.styles = css;
        },
      });
      this.moves = [];
    }
    async open(file) {
      this.file = file;
      if (trouble === 'never-opens') return new Promise(() => {});
      if (trouble === 'reports-an-error') {
        // As when foliate's "page loaded" handler throws: the browser hears of it, the promise never settles.
        setTimeout(() => {
          const error = new TypeError('null is not an object (evaluating \'doc.body\')');
          window.dispatchEvent(new ErrorEvent('error', { error, message: error.message, filename: 'https://b.test/foliate/paginator.js' }));
        }, 0);
        return new Promise(() => {});
      }
      this.isFixedLayout = file.name.endsWith('.pdf');
      this.book = {
        sections: [{}, {}, {}, {}],
        toc: [{ label: 'One', href: 'ch1.xhtml', subitems: [{ label: 'One A', href: 'ch1.xhtml#a' }] }],
      };
      opened.push(this);
    }
    async init(where) {
      if (trouble === 'lost-place' && where.lastLocation) return new Promise(() => {});
      this.started = where;
    }
    goLeft() {
      this.moves.push('left');
    }
    goRight() {
      this.moves.push('right');
    }
    goToFraction(f) {
      this.moves.push(f);
    }
    goTo(href) {
      this.moves.push(href);
    }
    close() {}
  }
  customElements.define('foliate-view', FakeView);
});

function reply(status, body) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
    blob: () => Promise.resolve(new Blob(['book bytes'])),
  });
}

function mockFetch({ format = 'epub', place = { location: null, fraction: 0 }, reader = READER_DEFAULTS } = {}) {
  const fn = vi.fn((url, init = {}) => {
    const key = `${init.method || 'GET'} ${url}`;
    if (key === 'GET /api/me/settings') return reply(200, { reader });
    if (key === 'GET /api/items/b1') return reply(200, { id: 'b1', title: 'Rama', ebook: { format, readable: true, size: 3460300 } });
    if (key === 'GET /api/items/b1/reading') return reply(200, place);
    if (key === 'GET /api/items/b1/ebook') return reply(200, null);
    if (key === 'PUT /api/items/b1/reading') return reply(200, { saved: true });
    if (key === 'PATCH /api/me/settings') return reply(200, { reader: { ...reader, ...JSON.parse(init.body).reader } });
    return reply(404, { detail: 'Not here.' });
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

function renderReader() {
  return render(
    <MemoryRouter initialEntries={['/read/b1']}>
      <Routes>
        <Route path="/read/:id" element={<Reader />} />
      </Routes>
    </MemoryRouter>,
  );
}

const lastView = () => opened[opened.length - 1];
const saves = (fetchMock) =>
  fetchMock.mock.calls.filter(([, init = {}]) => init.method === 'PUT').map(([, init]) => JSON.parse(init.body));
const settingsSaves = (fetchMock) =>
  fetchMock.mock.calls.filter(([, init = {}]) => init.method === 'PATCH').map(([, init]) => JSON.parse(init.body));

describe('the ebook reader', () => {
  it('opens at the saved place, turns pages and saves where you are', async () => {
    const cfi = 'epubcfi(/6/4!/4/2/1:0)';
    const fetchMock = mockFetch({ place: { location: cfi, fraction: 0.1 } });
    renderReader();
    expect(await screen.findByRole('button', { name: 'Next page' })).toBeInTheDocument();
    const view = lastView();
    expect(view.file.name).toBe('book.epub');
    expect(view.started).toEqual({ lastLocation: cfi });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Next page' }));
    await user.click(screen.getByRole('button', { name: 'Previous page' }));
    expect(view.moves).toEqual(['right', 'left']);
    view.dispatchEvent(
      new CustomEvent('relocate', { detail: { cfi: 'epubcfi(/6/8!/4/2)', fraction: 0.42, tocItem: { label: 'Chapter 3' } } }),
    );
    expect(await screen.findByText('42%')).toBeInTheDocument();
    expect(screen.getByText('Chapter 3')).toBeInTheDocument();
    await vi.waitFor(() => expect(saves(fetchMock)).toEqual([{ location: 'epubcfi(/6/8!/4/2)', fraction: 0.42 }]), {
      timeout: 4000,
    });
    // The chapters list.
    await user.selectOptions(screen.getByLabelText('Chapters'), 'ch1.xhtml#a');
    expect(view.moves).toContain('ch1.xhtml#a');
  });

  it('turns the page with a swipe that starts on the sides, and with a tap there', async () => {
    mockFetch();
    renderReader();
    await screen.findByRole('button', { name: 'Next page' });
    const view = lastView();
    const swipe = (el, [x0, y0], [x1, y1]) => {
      fireEvent.touchStart(el, { changedTouches: [{ clientX: x0, clientY: y0 }] });
      fireEvent.touchEnd(el, { changedTouches: [{ clientX: x1, clientY: y1 }] });
    };
    swipe(screen.getByTestId('tap-right'), [300, 200], [220, 210]); // to the left: the next page
    swipe(screen.getByTestId('tap-left'), [40, 200], [120, 190]); // to the right: back
    swipe(screen.getByTestId('tap-right'), [300, 200], [290, 200]); // too short
    swipe(screen.getByTestId('tap-right'), [300, 200], [260, 300]); // mostly down
    expect(view.moves).toEqual(['right', 'left']);
    fireEvent.click(screen.getByTestId('tap-left'));
    expect(view.moves).toEqual(['right', 'left', 'left']);
    // The side areas are for fingers; the page buttons below carry the names.
    expect(screen.getAllByRole('button', { name: /page$/ }).map((b) => b.getAttribute('aria-label'))).toEqual([
      'Previous page',
      'Next page',
    ]);
  });

  it('has page buttons in place of the jump bar inside the phone apps', async () => {
    window.sessionStorage.setItem('bookend.inApp', '1');
    mockFetch();
    renderReader();
    await screen.findByRole('button', { name: 'Next page' });
    expect(screen.queryByLabelText('Place in the book')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Chapters')).toBeInTheDocument();
  });

  it('has every book option behind the gear, saved once to the account', async () => {
    const fetchMock = mockFetch();
    renderReader();
    await screen.findByRole('button', { name: 'Next page' });
    const view = lastView();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Reading settings' }));
    const panel = screen.getByRole('group', { name: 'Reading settings' });
    await user.click(within(panel).getByRole('button', { name: 'Bigger text' }));
    await user.click(within(panel).getByRole('radio', { name: 'Sans serif' }));
    await user.click(within(panel).getByRole('button', { name: 'More space between lines' }));
    await user.click(within(panel).getByRole('radio', { name: 'Large' }));
    expect(within(panel).getByText('1.6')).toBeInTheDocument();
    expect(within(panel).getByRole('radio', { name: 'Large' })).toHaveAttribute('aria-checked', 'true');
    await vi.waitFor(() => expect(view.renderer.styles).toContain('line-height: 1.6'));
    expect(view.renderer.styles).toContain('system-ui');
    await user.click(within(panel).getByRole('radio', { name: 'Scroll down' }));
    await vi.waitFor(() => expect(view.renderer.attrs.flow).toBe('scrolled'));
    // Comics' options aren't here.
    expect(within(panel).queryByText('Fit each page to')).not.toBeInTheDocument();
    await vi.waitFor(() => expect(settingsSaves(fetchMock)).toEqual([
      { reader: { text_size: 110, font: 'sans', line_spacing: 1.6, margins: 'large', layout: 'scroll' } },
    ]), { timeout: 3000 });
  });

  it('has presets, and brings the reader’s own mix back as Custom', async () => {
    window.localStorage.removeItem(CUSTOM_KEY);
    const fetchMock = mockFetch();
    renderReader();
    await screen.findByRole('button', { name: 'Next page' });
    const view = lastView();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Reading settings' }));
    const panel = screen.getByRole('group', { name: 'Reading settings' });
    const presets = within(panel).getByRole('radiogroup', { name: 'Presets' });
    const preset = (name) => within(presets).getByRole('radio', { name });
    // The defaults are the Dark preset; Custom has nothing to bring back yet.
    expect(preset('Dark')).toHaveAttribute('aria-checked', 'true');
    expect(preset('Custom')).toBeDisabled();
    expect(preset('Night')).toHaveAccessibleDescription('Amber on black, for bed');

    await user.click(preset('Night'));
    expect(preset('Night')).toHaveAttribute('aria-checked', 'true');
    await vi.waitFor(() => expect(view.renderer.styles).toContain('#e0a04a'));
    expect(screen.getByTestId('warmth')).toBeInTheDocument();
    // Changing anything after a preset makes it Custom, kept on this device.
    await user.click(within(panel).getByRole('button', { name: 'Bigger text' }));
    expect(preset('Custom')).toHaveAttribute('aria-checked', 'true');
    expect(preset('Night')).toHaveAttribute('aria-checked', 'false');
    expect(readCustom()).toMatchObject({ theme: 'night', text_size: 120 });
    await user.click(preset('High contrast'));
    expect(preset('High contrast')).toHaveAttribute('aria-checked', 'true');
    await vi.waitFor(() => expect(view.renderer.styles).toContain('line-height: 1.8'));
    // Custom brings the mix back.
    await user.click(preset('Custom'));
    expect(preset('Custom')).toHaveAttribute('aria-checked', 'true');
    expect(within(panel).getByText('120%')).toBeInTheDocument();
    await vi.waitFor(() => expect(settingsSaves(fetchMock).at(-1)).toEqual({
      reader: { ...PRESETS.find((p) => p.id === 'night').values, text_size: 120 },
    }), { timeout: 3000 });
  });

  it('goes full screen and back: the button, a tap in the middle of the page, Esc', async () => {
    window.sessionStorage.setItem('bookend.inApp', '1');
    const told = [];
    window.ReactNativeWebView = { postMessage: (m) => told.push(JSON.parse(m)) };
    // A phone: a touch screen, no mouse.
    const media = vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({
      matches: false, media: query, addEventListener() {}, removeEventListener() {},
    }));
    // A page of the book as foliate loads it (a stand-in for its document:
    // the taps only need its events and its selection).
    const page = document.createElement('div');
    try {
      mockFetch();
      renderReader();
      await screen.findByRole('button', { name: 'Next page' });
      page.innerHTML = '<p>Words and <a href="#n">a note</a></p>';
      let selected = '';
      page.getSelection = () => ({ isCollapsed: !selected });
      document.body.append(page);
      lastView().dispatchEvent(new CustomEvent('load', { detail: { doc: page, index: 0 } }));
      const words = page.querySelector('p');
      const touch = (el, dx = 0) => {
        fireEvent.touchStart(el, { touches: [{ screenX: 100, screenY: 100 }], changedTouches: [{ screenX: 100, screenY: 100 }] });
        fireEvent.touchEnd(el, { touches: [], changedTouches: [{ screenX: 100 + dx, screenY: 100 }] });
      };
      const barsShown = () => screen.queryByRole('button', { name: 'Next page' }) !== null;

      await userEvent.setup().click(screen.getByRole('button', { name: 'Full screen' }));
      expect(barsShown()).toBe(false);
      expect(screen.queryByRole('button', { name: 'Reading settings' })).not.toBeInTheDocument();
      expect(screen.getByTestId('book-area')).toHaveClass('reader-full');
      expect(screen.getByRole('status')).toHaveTextContent('Tap the middle of the page to show the bars again.');
      // A swipe, a tap on a link or one that ends picking words isn't a tap on the page.
      touch(words, 40);
      touch(page.querySelector('a'));
      selected = 'Words';
      touch(words);
      selected = '';
      expect(barsShown()).toBe(false);
      touch(words);
      expect(barsShown()).toBe(true);
      expect(screen.getByTestId('book-area')).toHaveClass('reader-height');
      touch(words);
      expect(barsShown()).toBe(false);
      fireEvent.keyDown(window, { key: 'Escape' });
      expect(barsShown()).toBe(true);
      // The phone app heard each change, to hide or show its own bar too.
      expect(told.map((m) => m.fullScreen)).toEqual([false, true, false, true, false]);
      expect(told.every((m) => m.bookend === 1)).toBe(true);
    } finally {
      delete window.ReactNativeWebView;
      media.mockRestore();
      page.remove();
    }
  });

  it('applies the reader settings', async () => {
    mockFetch({ reader: { ...READER_DEFAULTS, theme: 'sepia', layout: 'scroll', font: 'serif' } });
    renderReader();
    await screen.findByLabelText('Place in the book');
    const view = lastView();
    await vi.waitFor(() => expect(view.renderer.attrs.flow).toBe('scrolled'));
    expect(view.renderer.styles).toContain('#f4ecd8');
    expect(view.renderer.styles).toContain('Georgia');
    expect(view.started).toEqual({ showTextStart: true });
    // Scrolling books have no page buttons.
    expect(screen.queryByRole('button', { name: 'Next page' })).not.toBeInTheDocument();
  });

  it('keeps PDF places as page numbers', async () => {
    const fetchMock = mockFetch({ format: 'pdf', place: { location: '3', fraction: 0.5 } });
    renderReader();
    await screen.findByRole('button', { name: 'Next page' });
    const view = lastView();
    expect(view.started).toEqual({ lastLocation: 2 });
    view.renderer.dispatchEvent(new CustomEvent('relocate', { detail: { index: 3, fraction: 0 } }));
    await vi.waitFor(() => expect(saves(fetchMock)).toEqual([{ location: '4', fraction: 1 }]), { timeout: 4000 });
  });

  it('says so when the reader engine is missing', async () => {
    loadFoliate.mockRejectedValueOnce(new Error('404'));
    mockFetch();
    renderReader();
    expect(await screen.findByRole('alert')).toHaveTextContent('The ebook reader isn’t on this server yet.');
  });

  it('gives up with a message when a book never opens', async () => {
    trouble = 'never-opens';
    LIMITS.open = 50;
    mockFetch();
    renderReader();
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('This book didn’t open (reading the file): reading the file took too long');
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.queryByText('Opening the book…')).not.toBeInTheDocument();
  });

  it('shows the error the reader reports to the browser, at once', async () => {
    trouble = 'reports-an-error';
    mockFetch();
    renderReader();
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This book didn’t open (reading the file): TypeError: null is not an object (evaluating \'doc.body\')',
    );
  });

  it('opens at the start when the saved place can’t be found', async () => {
    trouble = 'lost-place';
    LIMITS.place = 50;
    mockFetch({ place: { location: 'epubcfi(/6/99!/4/2)', fraction: 0.3 } });
    renderReader();
    await screen.findByRole('button', { name: 'Next page' });
    expect(lastView().started).toEqual({ showTextStart: true });
    expect(screen.getByText('Couldn’t find your place, so the book opened at the start.')).toBeInTheDocument();
  });

  it('says how big the book is while getting it', async () => {
    const fetchMock = mockFetch();
    const answer = fetchMock.getMockImplementation();
    let release;
    fetchMock.mockImplementation((url, init) =>
      url === '/api/items/b1/ebook' ? new Promise((done) => (release = () => done(answer(url, init)))) : answer(url, init),
    );
    renderReader();
    expect(await screen.findByText('Getting the book (3.3 MB)…')).toBeInTheDocument();
    release();
    await screen.findByRole('button', { name: 'Next page' });
  });

  it('leaves out the link back to the book inside the phone app', async () => {
    window.sessionStorage.setItem('bookend.inApp', '1');
    mockFetch();
    renderReader();
    await screen.findByRole('button', { name: 'Next page' });
    expect(screen.queryByRole('link', { name: /Rama/ })).not.toBeInTheDocument();
  });

  it('keeps the link back to the book on the website', async () => {
    mockFetch();
    renderReader();
    expect(await screen.findByRole('link', { name: '← Rama' })).toBeInTheDocument();
  });
});

describe('opening helpers', () => {
  it('puts a time limit on a step', async () => {
    await expect(withLimit(new Promise(() => {}), 10, 'too slow')).rejects.toThrow('too slow');
    await expect(withLimit(Promise.resolve(7), 1000, 'too slow')).resolves.toBe(7);
  });

  it('says which step went wrong', () => {
    expect(openProblem('reading the file', new TypeError('bad zip'))).toBe('This book didn’t open (reading the file): TypeError: bad zip');
  });

  it('gives sizes in words', () => {
    expect(sizeInWords(3460300)).toBe('3.3 MB');
    expect(sizeInWords(5000)).toBe('5 KB');
    expect(sizeInWords(null)).toBe('');
  });

  it('notes a page opened by the phone app and tidies its address', () => {
    const history = { state: null, replaceState: vi.fn() };
    noteInApp({ search: '?x=1&in_app=1', pathname: '/read/b1', hash: '' }, history);
    expect(inApp()).toBe(true);
    expect(history.replaceState).toHaveBeenCalledWith(null, '', '/read/b1?x=1');
    window.sessionStorage.clear();
    noteInApp({ search: '', pathname: '/read/b1', hash: '' }, history);
    expect(inApp()).toBe(false);
  });
});

describe('reading presets', () => {
  it('knows which preset settings are, or that they are the reader’s own', () => {
    expect(presetFor(READER_DEFAULTS)).toBe('dark');
    expect(presetFor({ ...READER_DEFAULTS, layout: 'scroll' })).toBe('dark'); // not part of a preset
    expect(presetFor({ ...READER_DEFAULTS, text_size: 120 })).toBe('custom');
    const sepia = PRESETS.find((p) => p.id === 'sepia').values;
    expect(presetFor({ ...READER_DEFAULTS, ...sepia, line_spacing: 1.6000000001 })).toBe('sepia');
    // Each preset is one the server takes, and no two are the same.
    expect(new Set(PRESETS.map((p) => JSON.stringify(p.values))).size).toBe(PRESETS.length);
    for (const p of PRESETS) expect(presetFor({ ...READER_DEFAULTS, ...p.values })).toBe(p.id);
  });

  it('brings back only a whole saved mix', () => {
    window.localStorage.setItem(CUSTOM_KEY, JSON.stringify({ theme: 'night' }));
    expect(readCustom()).toBeNull();
    window.localStorage.setItem(CUSTOM_KEY, 'not json');
    expect(readCustom()).toBeNull();
    window.localStorage.removeItem(CUSTOM_KEY);
  });
});

describe('reader helpers', () => {
  it('turns settings into the book’s styles and layout', () => {
    const css = bookStyles({ ...READER_DEFAULTS, text_size: 130, line_spacing: 1.8 });
    expect(css).toContain('font-size: 130%');
    expect(css).toContain('line-height: 1.8');
    expect(css).not.toContain('font-family');
    expect(layoutAttributes({ ...READER_DEFAULTS, margins: 'large' })).toMatchObject({ flow: 'paginated', gap: '12%' });
  });

  it('reads saved places', () => {
    expect(startAt(null, false)).toBeNull();
    expect(startAt({ location: 'epubcfi(/6/2)' }, false)).toBe('epubcfi(/6/2)');
    expect(startAt({ location: '12' }, false)).toBeNull();
    expect(startAt({ location: '12' }, true)).toBe(11);
    expect(startAt({ location: 'epubcfi(/6/2)' }, true)).toBeNull();
    expect(pdfPlace(0, 10)).toEqual({ location: '1', fraction: 0.1 });
  });
});
