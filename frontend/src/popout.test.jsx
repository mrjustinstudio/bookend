import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { setBase } from './base.js';
import Mini from './pages/Mini.jsx';
import Player from './pages/Player.jsx';
import { fitWindow } from './player/fitWindow.js';
import PlayerBar from './player/PlayerBar.jsx';
import { PlayerProvider } from './player/PlayerContext.jsx';
import {
  miniHome,
  miniUrl,
  PlayerLink,
  POPOUT_FEATURES,
  POPOUT_NAME,
  POPUP_BLOCKED,
  popoutFeatures,
  readMiniQuery,
  savedLayout,
  saveLayout,
  STALE_MS,
} from './player/link.js';
import { makeEngine, manualTimers } from './player/testing.js';

// A stand-in for BroadcastChannel: every channel made from one bus hears the
// others, right away.
function bus() {
  const members = new Set();
  return () => {
    const channel = {
      listeners: new Set(),
      postMessage(data) {
        members.forEach((m) => m !== channel && m.listeners.forEach((fn) => fn({ data })));
      },
      addEventListener: (_, fn) => channel.listeners.add(fn),
      removeEventListener: (_, fn) => channel.listeners.delete(fn),
      close: () => members.delete(channel),
    };
    members.add(channel);
    return channel;
  };
}

// A window: its own engine and link on the shared bus.
function aWindow(newChannel, { mini = false, id } = {}) {
  const made = makeEngine();
  const timers = manualTimers();
  const closeWindow = vi.fn();
  const link = new PlayerLink({ player: made.engine, channel: newChannel(), mini, id, timers, closeWindow });
  link.start();
  return { ...made, link, timers, closeWindow };
}

async function playing(win, item = 'item-armada') {
  await win.engine.start(item);
  win.audio.emit('loadedmetadata');
}

describe('the pop-out address', () => {
  it('carries the book, the place and whether it was playing', () => {
    expect(miniUrl('item-armada', 150.7, true)).toBe('/mini?item=item-armada&t=150&play=1');
    expect(readMiniQuery('?item=item-armada&t=150&play=1')).toEqual({ item: 'item-armada', at: 150, play: true, layout: 'tall' });
    expect(readMiniQuery('?item=x')).toEqual({ item: 'x', at: null, play: false, layout: 'tall' });
    expect(readMiniQuery('?item=x&t=-5')).toEqual({ item: 'x', at: null, play: false, layout: 'tall' });
  });
});

describe('popping out', () => {
  it('opens the small window at this place and stops here', async () => {
    const main = aWindow(bus());
    await playing(main);
    const open = vi.fn(() => ({}));
    expect(main.link.popOut(open)).toBe(true);
    expect(open).toHaveBeenCalledWith('/mini?item=item-armada&t=150&play=1', POPOUT_NAME, POPOUT_FEATURES);
    expect(main.engine.getState().session).toBe(null);
    expect(main.server.calls.some((c) => c.path === '/play/play-1/close')).toBe(true);
  });

  it('opens the small window under a URL base too', async () => {
    setBase('/bookend');
    try {
      const main = aWindow(bus());
      await playing(main);
      const open = vi.fn(() => ({}));
      main.link.popOut(open);
      expect(open).toHaveBeenCalledWith('/bookend/mini?item=item-armada&t=150&play=1', POPOUT_NAME, POPOUT_FEATURES);
    } finally {
      setBase('');
    }
  });

  it('keeps playing here when the browser blocks the window', async () => {
    const main = aWindow(bus());
    await playing(main);
    expect(main.link.popOut(() => null)).toBe(false);
    expect(main.engine.getState().session).not.toBe(null);
    expect(main.engine.getState().note).toBe(POPUP_BLOCKED);
  });
});

describe('windows in step', () => {
  it('shows what the pop-out plays, and sends it play, pause and skips', async () => {
    const newChannel = bus();
    const main = aWindow(newChannel, { id: 'main' });
    const mini = aWindow(newChannel, { mini: true, id: 'mini' });
    await playing(mini);

    const remote = main.link.getRemote();
    expect(remote).toMatchObject({ id: 'mini', item_id: 'item-armada', title: 'Armada', playing: true, mini: true });

    main.link.command('toggle');
    expect(mini.engine.getState().playing).toBe(false);
    expect(main.link.getRemote().playing).toBe(false);
    main.link.command('forward');
    expect(mini.engine.currentTime()).toBe(180);
    main.link.command('rewind');
    expect(mini.engine.currentTime()).toBe(170);
  });

  it('plays in one window at a time', async () => {
    const newChannel = bus();
    const one = aWindow(newChannel);
    const two = aWindow(newChannel);
    await playing(one);
    expect(one.engine.getState().playing).toBe(true);
    await playing(two, 'item-other');
    expect(two.engine.getState().playing).toBe(true);
    expect(one.engine.getState().playing).toBe(false);
  });

  it('hands the book back to the window that asks, from the same place', async () => {
    const newChannel = bus();
    const main = aWindow(newChannel, { id: 'main' });
    const mini = aWindow(newChannel, { mini: true, id: 'mini' });
    await playing(mini);
    mini.engine.seekTo(200);

    main.link.command('hand-back');
    await vi.waitFor(() => expect(main.engine.getState().session).not.toBe(null));
    expect(mini.engine.getState().session).toBe(null);
    expect(mini.closeWindow).toHaveBeenCalled();
    expect(main.engine.getState().time).toBe(200);
    expect(main.link.getRemote()).toBe(null);
  });

  it('forgets a window that closed or went quiet', async () => {
    const newChannel = bus();
    const main = aWindow(newChannel);
    const mini = aWindow(newChannel, { mini: true });
    await playing(mini);
    expect(main.link.getRemote()).not.toBe(null);
    mini.link.leave();
    expect(main.link.getRemote()).toBe(null);

    await playing(aWindow(newChannel, { mini: true }), 'item-other');
    expect(main.link.getRemote()).not.toBe(null);
    main.timers.runAll(); // nothing heard for STALE_MS
    expect(STALE_MS).toBeGreaterThan(2000);
    expect(main.link.getRemote()).toBe(null);
  });

  it('ignores messages that are not for it', async () => {
    const main = aWindow(bus(), { id: 'main' });
    await playing(main);
    main.link.onMessage({ data: { type: 'command', to: 'someone-else', action: 'toggle', from: 'x' } });
    main.link.onMessage({ data: { type: 'command', to: 'main', action: 'delete-everything', from: 'x' } });
    main.link.onMessage({ data: 'nonsense' });
    expect(main.engine.getState().playing).toBe(true);
  });
});

describe('on screen', () => {
  function renderMain(newChannel) {
    const main = aWindow(newChannel, { id: 'main' });
    render(
      <MemoryRouter initialEntries={['/library']}>
        <PlayerProvider engine={main.engine} link={main.link}>
          <PlayerBar />
        </PlayerProvider>
      </MemoryRouter>,
    );
    return main;
  }

  it('the player bar shows the pop-out and its buttons reach it', async () => {
    const newChannel = bus();
    renderMain(newChannel);
    const mini = aWindow(newChannel, { mini: true, id: 'mini' });
    await act(() => playing(mini));

    expect(screen.getByText('Playing in the pop-out window')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Pause' }));
    expect(mini.engine.getState().playing).toBe(false);
    expect(await screen.findByRole('button', { name: 'Play' })).toBeInTheDocument();
    expect(screen.getByText('Paused in the pop-out window')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Play here' }));
    expect(await screen.findByRole('link', { name: 'Open the player: Armada' })).toBeInTheDocument();
    expect(mini.closeWindow).toHaveBeenCalled();
  });

  it('the bar offers the pop-out while a book plays here', async () => {
    const main = renderMain(bus());
    await act(() => playing(main));
    const open = vi.spyOn(window, 'open').mockReturnValue({});
    await userEvent.setup().click(screen.getByRole('button', { name: 'Pop out the player' }));
    expect(open).toHaveBeenCalledWith('/mini?item=item-armada&t=150&play=1', POPOUT_NAME, POPOUT_FEATURES);
    open.mockRestore();
  });

  it('the pop-out window starts the book at the place it was given', async () => {
    const mini = aWindow(bus(), { mini: true });
    render(
      <MemoryRouter initialEntries={['/mini?item=item-armada&t=42']}>
        <PlayerProvider engine={mini.engine} link={mini.link}>
          <Routes>
            <Route path="/mini" element={<Mini />} />
          </Routes>
        </PlayerProvider>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Armada' })).toBeInTheDocument();
    expect(mini.engine.getState().time).toBe(42);
    expect(mini.engine.getState().playing).toBe(false); // it wasn't playing
    expect(screen.queryByRole('button', { name: /Pop out/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Ernest Cline' })).not.toBeInTheDocument();
    expect(screen.getByText('Ernest Cline')).toBeInTheDocument();
  });
});

describe('the pop-out shapes', () => {
  afterEach(() => {
    localStorage.clear();
    window.name = '';
    document.documentElement.style.overflowX = '';
    document.documentElement.style.overflowY = '';
  });

  it('a wide pop-out says so in its address and opens wide and short', () => {
    expect(miniUrl('item-armada', 150.7, true, 'wide')).toBe('/mini?item=item-armada&t=150&play=1&layout=wide');
    expect(readMiniQuery('?item=x&layout=wide').layout).toBe('wide');
    expect(readMiniQuery('?item=x&layout=sideways').layout).toBe('tall');
    expect(miniHome('x', 'wide')).toBe('/mini?item=x&layout=wide');
    expect(miniHome('x')).toBe('/mini?item=x');
    expect(popoutFeatures('wide')).toBe('popup=yes,width=760,height=256');
    expect(popoutFeatures()).toBe(POPOUT_FEATURES);
  });

  it('remembers the shape used last', async () => {
    expect(savedLayout()).toBe('tall');
    saveLayout('wide');
    expect(savedLayout()).toBe('wide');
    const main = aWindow(bus());
    await playing(main);
    const open = vi.fn(() => ({}));
    main.link.popOut(open);
    expect(open).toHaveBeenCalledWith('/mini?item=item-armada&t=150&play=1&layout=wide', POPOUT_NAME, popoutFeatures('wide'));
  });

  it('the player page pops out tall or wide', async () => {
    const main = aWindow(bus(), { id: 'main' });
    await playing(main);
    render(
      <MemoryRouter initialEntries={['/player']}>
        <PlayerProvider engine={main.engine} link={main.link}>
          <Player />
        </PlayerProvider>
      </MemoryRouter>,
    );
    const open = vi.spyOn(window, 'open').mockReturnValue({});
    await userEvent.setup().click(screen.getByRole('button', { name: 'Pop out the player, wide' }));
    expect(open).toHaveBeenCalledWith('/mini?item=item-armada&t=150&play=1&layout=wide', POPOUT_NAME, popoutFeatures('wide'));
    expect(savedLayout()).toBe('wide');
    open.mockRestore();
  });

  function renderMini(address) {
    const mini = aWindow(bus(), { mini: true });
    const view = render(
      <MemoryRouter initialEntries={[address]}>
        <PlayerProvider engine={mini.engine} link={mini.link}>
          <Routes>
            <Route path="/mini" element={<Mini />} />
          </Routes>
        </PlayerProvider>
      </MemoryRouter>,
    );
    return { mini, view };
  }

  it('the wide pop-out has everything beside the cover, and can switch to tall', async () => {
    const { view } = renderMini('/mini?item=item-armada&t=42&layout=wide');
    expect(await screen.findByRole('heading', { name: 'Armada' })).toBeInTheDocument();
    expect(view.container.querySelector('[data-layout="wide"]')).not.toBe(null);
    for (const name of ['Previous chapter', 'Rewind 10 seconds', 'Play', 'Skip forward 30 seconds', 'Next chapter', 'Slower', 'Faster']) {
      expect(screen.getByRole('button', { name })).toBeInTheDocument();
    }
    expect(screen.queryByRole('button', { name: /Pop out/ })).not.toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Sleep timer' }));
    expect(screen.getByRole('menuitem', { name: 'End of chapter' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Sleep timer' }));

    await user.click(screen.getByRole('button', { name: 'Make the player tall' }));
    expect(view.container.querySelector('[data-layout="tall"]')).not.toBe(null);
    expect(savedLayout()).toBe('tall');
    await user.click(screen.getByRole('button', { name: 'Make the player wide' }));
    expect(view.container.querySelector('[data-layout="wide"]')).not.toBe(null);
    expect(savedLayout()).toBe('wide');
  });

  it('the pop-out window sizes itself to its shape, with no scrollbars', async () => {
    window.name = POPOUT_NAME;
    const resize = vi.spyOn(window, 'resizeTo').mockImplementation(() => {});
    renderMini('/mini?item=item-armada&layout=wide');
    expect(await screen.findByRole('heading', { name: 'Armada' })).toBeInTheDocument();
    await vi.waitFor(() => expect(resize).toHaveBeenCalled());
    const frame = Math.max(0, window.outerWidth - window.innerWidth);
    expect(resize.mock.calls[0][0]).toBe(760 + frame);
    expect(document.documentElement.style.overflowX).toBe('hidden');
    resize.mockRestore();
  });
});

describe('fitting the window', () => {
  function fakeWindow({ inner = [360, 640], frame = [16, 80], screenHeight = 1000 } = {}) {
    const win = {
      innerWidth: inner[0],
      innerHeight: inner[1],
      outerWidth: inner[0] + frame[0],
      outerHeight: inner[1] + frame[1],
      screen: { availHeight: screenHeight },
      resizeTo: vi.fn((w, h) => {
        Object.assign(win, { outerWidth: w, outerHeight: h, innerWidth: w - frame[0], innerHeight: h - frame[1] });
      }),
    };
    return win;
  }

  it('makes the inside exactly the content, at the shape\'s width', () => {
    const win = fakeWindow();
    expect(fitWindow(win, 212.3, 760)).toEqual({ resized: true, capped: false });
    expect(win.resizeTo).toHaveBeenCalledWith(776, 293);
    expect([win.innerWidth, win.innerHeight]).toEqual([760, 213]);
  });

  it('leaves the width to the person after that, and does nothing when it fits', () => {
    const win = fakeWindow({ inner: [500, 300] });
    fitWindow(win, 450);
    expect(win.resizeTo).toHaveBeenCalledWith(516, 530);
    expect(fitWindow(win, 450)).toEqual({ resized: false, capped: false });
    expect(win.resizeTo).toHaveBeenCalledTimes(1);
  });

  it('stops at the screen, and then the page scrolls', () => {
    const win = fakeWindow({ screenHeight: 900 });
    expect(fitWindow(win, 2000, 360)).toEqual({ resized: true, capped: true });
    expect(win.innerHeight).toBe(820);
  });
});
