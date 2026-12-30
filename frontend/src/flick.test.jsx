import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import ComicReader from './pages/ComicReader.jsx';
import { READER_DEFAULTS } from './reader/settings.js';
import {
  dragAxis, dragOffset, edgeTurn, flickTurn, makeTracker, scrollEdges, slideMs, turnDistance, zoomEdges,
} from './reader/flick.js';
import { newPresses } from './reader/gamepad.js';

// Turning comic pages with a finger (reader/flick.js and ComicReader.jsx).

describe('the flick rules', () => {
  it('measures the finger’s speed over its last moments, and a finger that stopped has none', () => {
    const t = makeTracker();
    t.add(200, 100, 0);
    t.add(180, 100, 20);
    t.add(150, 102, 40);
    expect(t.velocity().vx).toBeCloseTo(-1.25);
    expect(t.velocity().vy).toBeCloseTo(0.05);
    const held = makeTracker();
    held.add(200, 100, 0);
    held.add(150, 100, 40);
    held.add(150, 100, 400); // held still, then let go
    expect(held.velocity().vx).toBe(0);
    expect(makeTracker().velocity()).toEqual({ vx: 0, vy: 0 });
  });

  it('tells a tap from a drag, and which way the drag goes', () => {
    expect(dragAxis(5, -4)).toBeNull();
    expect(dragAxis(-20, 6)).toBe('x');
    expect(dragAxis(6, 20)).toBe('y');
  });

  it('turns on a short fast flick, but not on a short slow drag', () => {
    expect(flickTurn({ dx: -30, vx: -0.8, width: 400 })).toBe(1);
    expect(flickTurn({ dx: 30, vx: 0.8, width: 400 })).toBe(-1);
    expect(flickTurn({ dx: -30, vx: -0.1, width: 400 })).toBe(0);
    // Too short even for a flick.
    expect(flickTurn({ dx: -8, vx: -2, width: 400 })).toBe(0);
  });

  it('turns on a slow drag past a quarter of the page (at most 140 px)', () => {
    expect(turnDistance(400)).toBe(100);
    expect(turnDistance(1200)).toBe(140);
    expect(turnDistance(0)).toBe(32);
    expect(flickTurn({ dx: -101, vx: 0, width: 400 })).toBe(1);
    expect(flickTurn({ dx: -99, vx: 0, width: 400 })).toBe(0);
    expect(flickTurn({ dx: 150, vx: 0, width: 1200 })).toBe(-1);
  });

  it('slides back when the flick is thrown back the way it came', () => {
    expect(flickTurn({ dx: -150, vx: 0.9, width: 400 })).toBe(0);
  });

  it('follows the reading direction', () => {
    expect(flickTurn({ dx: 30, vx: 0.8, width: 400, rtl: true })).toBe(1);
    expect(flickTurn({ dx: -30, vx: -0.8, width: 400, rtl: true })).toBe(-1);
  });

  it('moves the page with the finger, but only a little where there is nothing to turn to', () => {
    expect(dragOffset(-50)).toBe(-50);
    expect(dragOffset(100, { canBack: false })).toBeCloseTo(30);
    expect(dragOffset(-100, { canBack: false })).toBe(-100);
    expect(dragOffset(100, { canBack: false, rtl: true })).toBe(100);
    expect(dragOffset(-100, { canForward: false })).toBeCloseTo(-30);
  });

  it('zoomed in, turns only from the edge the drag pulls past', () => {
    const flick = { dx: -40, vx: -1, width: 400 };
    expect(edgeTurn({ ...flick, atLeft: true, atRight: false })).toBe(0);
    expect(edgeTurn({ ...flick, atLeft: false, atRight: true })).toBe(1);
    expect(edgeTurn({ dx: 40, vx: 1, width: 400, atLeft: true })).toBe(-1);
    expect(edgeTurn({ dx: 40, vx: 1, width: 400, atLeft: true, rtl: true })).toBe(1);
    expect(edgeTurn({ dx: -10, vx: -0.05, width: 400, atRight: true })).toBe(0); // a small slow move
    expect(zoomEdges({ scale: 2, x: 0 }, 300)).toEqual({ atLeft: true, atRight: false });
    expect(zoomEdges({ scale: 2, x: -300 }, 300)).toEqual({ atLeft: false, atRight: true });
    expect(zoomEdges({ scale: 2, x: -150 }, 300)).toEqual({ atLeft: false, atRight: false });
    expect(scrollEdges({ scrollLeft: 0, scrollWidth: 600, clientWidth: 300 })).toEqual({ atLeft: true, atRight: false });
    expect(scrollEdges({ scrollLeft: 300, scrollWidth: 600, clientWidth: 300 })).toEqual({ atLeft: false, atRight: true });
  });

  it('slides quicker after a fast flick, within limits', () => {
    expect(slideMs(300, 0)).toBe(250);
    expect(slideMs(300, 3)).toBe(120);
    expect(slideMs(-900, 0)).toBe(260);
  });
});

describe('a controller’s shoulder buttons', () => {
  const pad = (index, held) => ({ index, buttons: Array.from({ length: 16 }, (_, b) => ({ pressed: held.includes(b) })) });

  it('count once per press, on each controller', () => {
    const was = new Map();
    expect(newPresses([pad(0, [5])], was)).toEqual(['right']);
    expect(newPresses([pad(0, [5])], was)).toEqual([]); // still held
    expect(newPresses([pad(0, [])], was)).toEqual([]);
    expect(newPresses([pad(0, [4]), null, pad(2, [5])], was)).toEqual(['left', 'right']);
    expect(newPresses(null, was)).toEqual([]);
  });
});

// --- the reader ------------------------------------------------------------------

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

const ONE = { ...READER_DEFAULTS, comic_spread: 'single' };

function open(over = {}, reader = ONE) {
  const chapter = {
    id: 1002, series_id: 10, series_name: 'Saga', title: '#2', pages: 3, manga: false,
    previous_id: 1001, next_id: 1003, place: { page: 1, pages: 3, finished: false }, ...over,
  };
  vi.stubGlobal('fetch', vi.fn((url, init = {}) => {
    const key = `${init.method || 'GET'} ${url}`;
    if (key === 'GET /api/me/settings') return reply(200, { reader });
    if (key === 'GET /api/comics/chapters/1002') return reply(200, chapter);
    if (key === 'PUT /api/comics/chapters/1002/place') return reply(200, JSON.parse(init.body));
    return reply(404, { detail: 'Not here.' });
  }));
  return render(
    <MemoryRouter initialEntries={['/comics/read/1002']}>
      <Routes>
        <Route path="/comics/read/:chapterId" element={<ComicReader />} />
      </Routes>
    </MemoryRouter>,
  );
}

let clock = 0;
beforeEach(() => {
  clock = 1000;
  vi.spyOn(performance, 'now').mockImplementation(() => clock);
});
// The page closes first (it saves your place as it goes); test-setup.js then
// takes the stand-in network away.
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const area = () => screen.getByTestId('comic-page');
const showing = () => screen.getAllByRole('img').map((i) => i.getAttribute('alt'));

// The first page is showing and the reader's key handler is in place. The
// picture can show before React runs the effect that adds the handler (more
// often on a busy machine), and a key pressed in between went to the old one.
async function readyForKeys() {
  await screen.findByRole('img', { name: 'Page 2' });
  await act(async () => {});
}

// A finger from one point to another in `ms`, in a few steps, held `hold` ms
// before letting go.
function swipe([x0, y0], [x1, y1], { ms = 60, steps = 4, hold = 0, id = 1 } = {}) {
  fireEvent.pointerDown(area(), { pointerId: id, clientX: x0, clientY: y0 });
  for (let i = 1; i <= steps; i += 1) {
    clock += ms / steps;
    fireEvent.pointerMove(area(), { pointerId: id, clientX: x0 + ((x1 - x0) * i) / steps, clientY: y0 + ((y1 - y0) * i) / steps });
  }
  clock += hold;
  fireEvent.pointerUp(area(), { pointerId: id, clientX: x1, clientY: y1 });
}

function tap(x) {
  vi.spyOn(area(), 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 300, height: 400 });
  fireEvent.click(area(), { clientX: x });
}

describe('flicking through a comic', () => {
  it('turns on a short quick flick, either way', async () => {
    open();
    await screen.findByRole('img', { name: 'Page 2' });
    swipe([200, 200], [170, 204], { ms: 40 });
    expect(showing()).toEqual(['Page 3']);
    swipe([100, 200], [130, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 2']);
  });

  it('doesn’t turn on a short slow drag, or a flick that stopped before letting go', async () => {
    open();
    await screen.findByRole('img', { name: 'Page 2' });
    swipe([200, 200], [170, 200], { ms: 800 });
    expect(showing()).toEqual(['Page 2']);
    swipe([200, 200], [170, 200], { ms: 40, hold: 400 });
    expect(showing()).toEqual(['Page 2']);
  });

  it('pulls the page with the finger, then slides it the rest of the way', async () => {
    open();
    await screen.findByRole('img', { name: 'Page 2' });
    Object.defineProperty(screen.getByTestId('comic-frame'), 'clientWidth', { configurable: true, value: 300 });
    fireEvent.pointerDown(area(), { pointerId: 1, clientX: 250, clientY: 200 });
    clock += 300;
    fireEvent.pointerMove(area(), { pointerId: 1, clientX: 160, clientY: 205 });
    expect(area().style.transform).toBe('translateX(-90px)');
    // The next page is beside it, already loaded.
    expect(screen.getByTestId('comic-right').querySelector('img').getAttribute('src')).toBe('/api/comics/chapters/1002/pages/2');
    expect(screen.getByTestId('comic-right').style.transform).toBe('translateX(calc(100% + -90px))');
    clock += 300;
    fireEvent.pointerUp(area(), { pointerId: 1, clientX: 160, clientY: 205 });
    expect(area().style.transform).toBe('translateX(-300px)');
    expect(area().style.transition).toMatch(/^transform \d+ms/);
    expect(showing()).toEqual(['Page 2']); // still sliding
    fireEvent.transitionEnd(area());
    expect(showing()).toEqual(['Page 3']);
    expect(area().style.transform).toBe('');
    // A drag that wasn't far or fast enough slides back.
    fireEvent.pointerDown(area(), { pointerId: 2, clientX: 250, clientY: 200 });
    clock += 500;
    fireEvent.pointerMove(area(), { pointerId: 2, clientX: 220, clientY: 200 });
    clock += 500;
    fireEvent.pointerUp(area(), { pointerId: 2, clientX: 220, clientY: 200 });
    expect(area().style.transform).toBe('');
    expect(showing()).toEqual(['Page 3']);
  });

  it('gives only a little before the first page', async () => {
    open({ place: null });
    await screen.findByRole('img', { name: 'Page 1' });
    fireEvent.pointerDown(area(), { pointerId: 1, clientX: 50, clientY: 200 });
    clock += 30;
    fireEvent.pointerMove(area(), { pointerId: 1, clientX: 150, clientY: 200 });
    expect(area().style.transform).toBe('translateX(30px)');
    clock += 30;
    fireEvent.pointerUp(area(), { pointerId: 1, clientX: 150, clientY: 200 });
    expect(showing()).toEqual(['Page 1']);
    expect(screen.queryByTestId('comic-left')).not.toBeInTheDocument();
  });

  it('finishes the issue with a flick from the last page, and comes back', async () => {
    open({ place: { page: 2, pages: 3, finished: false } });
    await screen.findByRole('img', { name: 'Page 3' });
    swipe([200, 200], [160, 200], { ms: 40 });
    expect(screen.getByText('You finished #2.')).toBeInTheDocument();
    swipe([100, 200], [140, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 3']);
  });

  it('reads manga right to left: a flick to the right goes forward', async () => {
    open({ manga: true, place: null });
    await screen.findByRole('img', { name: 'Page 1' });
    expect(screen.getByTestId('comic-left').querySelector('img').getAttribute('src')).toBe('/api/comics/chapters/1002/pages/1');
    swipe([100, 200], [140, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 2']);
    swipe([200, 200], [160, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 1']);
  });

  it('turns a whole spread per flick', async () => {
    open({ pages: 5, place: null }, READER_DEFAULTS);
    await screen.findByRole('img', { name: 'Page 1' });
    const srcs = (id) => [...screen.getByTestId(id).querySelectorAll('img')].map((i) => i.getAttribute('src').split('/').pop());
    expect(srcs('comic-right')).toEqual(['1', '2']);
    swipe([200, 200], [160, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 2', 'Page 3']);
    swipe([200, 200], [160, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 4', 'Page 5']);
    swipe([100, 200], [140, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 2', 'Page 3']);
  });

  it('doesn’t turn on an up or down drag, and that drag isn’t a tap', async () => {
    open();
    await screen.findByRole('img', { name: 'Page 2' });
    swipe([250, 100], [245, 300], { ms: 40 });
    tap(250); // the click the drag ends with
    expect(showing()).toEqual(['Page 2']);
    tap(250); // a real tap still turns
    expect(showing()).toEqual(['Page 3']);
  });

  it('takes sideways moves itself, and every move in full screen or zoomed in', async () => {
    open();
    await readyForKeys();
    expect(area().style.touchAction).toBe('pan-y'); // the bars below still scroll into view
    fireEvent.click(screen.getByRole('button', { name: 'Full screen' }));
    expect(area().style.touchAction).toBe('none');
    fireEvent.keyDown(window, { key: '+' });
    expect(area().style.touchAction).toBe('none');
  });

  it('lets pages fitted to the width scroll up and down, even in full screen', async () => {
    open({}, { ...ONE, comic_fit: 'width' });
    await screen.findByRole('img', { name: 'Page 2' });
    fireEvent.click(screen.getByRole('button', { name: 'Full screen' }));
    expect(area().style.touchAction).toBe('pan-y');
  });

  it('zoomed in, a drag moves about the page and only a flick past its edge turns', async () => {
    open();
    await readyForKeys();
    const box = screen.getByTestId('comic-zoom');
    vi.spyOn(box, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 300, height: 400 });
    Object.defineProperty(box, 'offsetWidth', { configurable: true, value: 300 });
    Object.defineProperty(box, 'offsetHeight', { configurable: true, value: 400 });
    fireEvent.keyDown(window, { key: '+' }); // 1.5x around the middle: x = -75 of 0 to -150
    expect(box.style.transform).toBe('translate(-75px, -100px) scale(1.5)');
    swipe([200, 200], [170, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 2']); // moved about, not at the edge to begin with
    expect(box.style.transform).toBe('translate(-105px, -100px) scale(1.5)');
    swipe([250, 200], [50, 200], { ms: 600, hold: 200 });
    expect(box.style.transform).toBe('translate(-150px, -100px) scale(1.5)'); // at the right edge now
    expect(showing()).toEqual(['Page 2']);
    swipe([200, 200], [160, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 3']);
    expect(screen.getByTestId('comic-zoom').style.transform).toBe('');
  });

  it('on a page wider than the screen, a drag scrolls it and a flick past its edge turns', async () => {
    open({}, { ...ONE, comic_fit: 'height' });
    await screen.findByRole('img', { name: 'Page 2' });
    const el = area();
    Object.defineProperty(el, 'scrollWidth', { configurable: true, value: 600 });
    Object.defineProperty(el, 'clientWidth', { configurable: true, value: 300 });
    Object.defineProperty(el, 'scrollLeft', { configurable: true, writable: true, value: 0 });
    swipe([250, 200], [150, 200], { ms: 40 });
    expect(el.scrollLeft).toBe(100);
    expect(showing()).toEqual(['Page 2']);
    el.scrollLeft = 300;
    swipe([250, 200], [210, 200], { ms: 40 });
    expect(showing()).toEqual(['Page 3']);
    expect(el.scrollLeft).toBe(0); // a new page starts at its left
  });

  it('turns with the keys, without turning twice from the page slider', async () => {
    open();
    await readyForKeys();
    expect(fireEvent.keyDown(window, { key: 'x' })).toBe(true); // not ours: left alone
    expect(showing()).toEqual(['Page 2']);
    expect(fireEvent.keyDown(window, { key: ' ' })).toBe(false); // handled: the page doesn't scroll as well
    expect(showing()).toEqual(['Page 3']);
    fireEvent.keyDown(window, { key: ' ', shiftKey: true });
    expect(showing()).toEqual(['Page 2']);
    fireEvent.keyDown(window, { key: 'PageDown' });
    expect(showing()).toEqual(['Page 3']);
    fireEvent.keyDown(window, { key: 'ArrowLeft' });
    expect(showing()).toEqual(['Page 2']);
    fireEvent.keyDown(screen.getByRole('slider', { name: 'Page' }), { key: 'ArrowRight' });
    expect(showing()).toEqual(['Page 2']);
    fireEvent.keyDown(window, { key: 'ArrowRight', ctrlKey: true });
    expect(showing()).toEqual(['Page 2']);
  });

  it('waits for the person’s reader settings before showing pages', async () => {
    // Before they come, the defaults would show two pages on a wide window,
    // and a turn then would skip to the end (what made the controller test
    // below fail now and then).
    let settingsCome;
    const settings = new Promise((ok) => {
      settingsCome = () => ok(reply(200, { reader: ONE }));
    });
    vi.stubGlobal('fetch', vi.fn((url, init = {}) => {
      const key = `${init.method || 'GET'} ${url}`;
      if (key === 'GET /api/me/settings') return settings;
      if (key === 'GET /api/comics/chapters/1002') {
        return reply(200, { id: 1002, series_id: 10, series_name: 'Saga', title: '#2', pages: 3, manga: false,
          previous_id: 1001, next_id: 1003, place: { page: 1, pages: 3, finished: false } });
      }
      return reply(404, { detail: 'Not here.' });
    }));
    render(
      <MemoryRouter initialEntries={['/comics/read/1002']}>
        <Routes>
          <Route path="/comics/read/:chapterId" element={<ComicReader />} />
        </Routes>
      </MemoryRouter>,
    );
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/comics/chapters/1002', expect.anything()));
    await act(async () => {});
    expect(screen.queryByRole('img', { name: 'Page 2' })).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    settingsCome();
    await screen.findByRole('img', { name: 'Page 2' });
    expect(showing()).toEqual(['Page 2']);
  });

  it('turns with a controller’s shoulder buttons', async () => {
    // The reader looks at the controller once a frame. happy-dom runs frames
    // on its own timer, so on a busy machine the look could come late and the
    // test failed now and then; here the test runs each frame itself.
    const frames = new Map();
    let last = 0;
    const raf = vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
      last += 1;
      frames.set(last, cb);
      return last;
    });
    const caf = vi.spyOn(window, 'cancelAnimationFrame').mockImplementation((id) => frames.delete(id));
    const frame = () => act(() => {
      const due = [...frames.values()];
      frames.clear();
      due.forEach((cb) => cb(0));
    });
    const pad = { index: 0, buttons: Array.from({ length: 16 }, () => ({ pressed: false })) };
    Object.defineProperty(navigator, 'getGamepads', { configurable: true, value: () => [pad] });
    try {
      open();
      await screen.findByRole('img', { name: 'Page 2' });
      expect(showing()).toEqual(['Page 2']); // one page at a time, as they chose
      expect(frames.size).toBe(1); // watching the controller
      pad.buttons[5].pressed = true;
      frame();
      expect(showing()).toEqual(['Page 3']);
      frame(); // still held: no second turn
      expect(showing()).toEqual(['Page 3']);
      pad.buttons[5].pressed = false;
      pad.buttons[4].pressed = true;
      frame();
      expect(showing()).toEqual(['Page 2']);
    } finally {
      delete navigator.getGamepads;
      raf.mockRestore();
      caf.mockRestore();
    }
  });

  it('tells the phone app while comics turn with swipes, and keeps the app’s page view from zooming', async () => {
    const postMessage = vi.fn();
    window.ReactNativeWebView = { postMessage };
    window.sessionStorage.setItem('bookend.inApp', '1');
    const meta = document.createElement('meta');
    meta.setAttribute('name', 'viewport');
    meta.setAttribute('content', 'width=device-width, initial-scale=1.0');
    document.head.appendChild(meta);
    try {
      const view = open();
      await screen.findByRole('img', { name: 'Page 2' });
      const notes = () => postMessage.mock.calls.map(([m]) => JSON.parse(m)).filter((m) => 'pageTurns' in m);
      expect(notes()).toEqual([{ bookend: 1, pageTurns: true }]);
      expect(meta.getAttribute('content')).toBe('width=device-width, initial-scale=1.0, maximum-scale=1, user-scalable=no');
      view.unmount();
      expect(notes()).toEqual([{ bookend: 1, pageTurns: true }, { bookend: 1, pageTurns: false }]);
      expect(meta.getAttribute('content')).toBe('width=device-width, initial-scale=1.0');
    } finally {
      meta.remove();
      delete window.ReactNativeWebView;
      window.sessionStorage.clear();
    }
  });

  it('leaves the website’s own zoom alone outside the app', async () => {
    const meta = document.createElement('meta');
    meta.setAttribute('name', 'viewport');
    meta.setAttribute('content', 'width=device-width, initial-scale=1.0');
    document.head.appendChild(meta);
    try {
      open();
      await screen.findByRole('img', { name: 'Page 2' });
      expect(meta.getAttribute('content')).toBe('width=device-width, initial-scale=1.0');
    } finally {
      meta.remove();
    }
  });

  it('doesn’t let a held finger bring up the picture’s menu or drag it (iPhone)', async () => {
    open();
    const page = await screen.findByRole('img', { name: 'Page 2' });
    for (const el of [area(), page]) {
      expect(el.className).toContain('[-webkit-touch-callout:none]');
      expect(el.className).toContain('[-webkit-user-drag:none]');
    }
  });
});
