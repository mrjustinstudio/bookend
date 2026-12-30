import fs from 'node:fs';
import path from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { noteInApp } from './inApp.js';
import { APP_LOOK_KEY, LOOK_KEY, applyLook, currentLook, lookChoice, setLookChoice, useLook, watchLook } from './look.js';
import { AppearanceSettings } from './pages/Settings.jsx';
import { LOOKS, draw } from '../scripts/bookend-icon.js';
import { plan } from '../scripts/make-web-icons.js';

const FRONTEND = process.cwd(); // vitest runs in frontend/
const read = (file) => fs.readFileSync(path.join(FRONTEND, file), 'utf8');

// A device that's light or dark, which a test can switch.
function device(light) {
  const listeners = new Set();
  const media = {
    matches: light,
    addEventListener: (_type, fn) => listeners.add(fn),
    removeEventListener: (_type, fn) => listeners.delete(fn),
  };
  vi.stubGlobal('matchMedia', vi.fn(() => media));
  return {
    switchTo(next) {
      media.matches = next;
      listeners.forEach((fn) => fn());
    },
  };
}

// The page's head as index.html has it, for the bits look.js changes.
function head() {
  document.head.innerHTML = `
    <meta name="theme-color" content="#18181b" />
    <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
    <link rel="manifest" href="/manifest.webmanifest" />`;
}

const html = () => document.documentElement;

beforeEach(() => {
  head();
  html().className = '';
  html().style.colorScheme = '';
});

afterEach(() => {
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe('the look', () => {
  it('follows the device until someone picks', () => {
    device(true);
    expect(lookChoice()).toBe('system');
    expect(currentLook()).toBe('light');
    device(false);
    expect(currentLook()).toBe('dark');
    window.localStorage.setItem(LOOK_KEY, 'light');
    expect(lookChoice()).toBe('light');
    expect(currentLook()).toBe('light');
    window.localStorage.setItem(LOOK_KEY, 'purple');
    expect(lookChoice()).toBe('system');
  });

  it('lets the phone app’s look win inside the app', () => {
    device(true);
    window.localStorage.setItem(LOOK_KEY, 'light');
    window.sessionStorage.setItem(APP_LOOK_KEY, 'dark');
    expect(currentLook()).toBe('dark');
  });

  it('puts the look on the page: class, browser controls, bar colour and icons', () => {
    device(false);
    window.localStorage.setItem(LOOK_KEY, 'light');
    expect(applyLook()).toBe('light');
    expect(html()).toHaveClass('light');
    expect(html()).not.toHaveClass('dark');
    expect(html().style.colorScheme).toBe('light');
    expect(document.querySelector('meta[name="theme-color"]')).toHaveAttribute('content', '#ffffff');
    expect(document.querySelector('link[rel="manifest"]')).toHaveAttribute('href', 'manifest-light.webmanifest');
    expect(document.querySelector('link[rel="apple-touch-icon"]')).toHaveAttribute('href', 'apple-touch-icon-light.png');
    window.localStorage.setItem(LOOK_KEY, 'dark');
    applyLook();
    expect(html()).toHaveClass('dark');
    expect(html().style.colorScheme).toBe('dark');
    expect(document.querySelector('meta[name="theme-color"]')).toHaveAttribute('content', '#18181b');
    expect(document.querySelector('link[rel="manifest"]')).toHaveAttribute('href', 'manifest.webmanifest');
  });

  it('keeps the choice, or forgets it for System', () => {
    device(false);
    setLookChoice('light');
    expect(window.localStorage.getItem(LOOK_KEY)).toBe('light');
    expect(html()).toHaveClass('light');
    setLookChoice('system');
    expect(window.localStorage.getItem(LOOK_KEY)).toBeNull();
    expect(html()).toHaveClass('dark');
  });

  it('switches with the device, and with another tab’s choice', () => {
    const phone = device(false);
    const stop = watchLook();
    expect(html()).toHaveClass('dark');
    phone.switchTo(true);
    expect(html()).toHaveClass('light');
    window.localStorage.setItem(LOOK_KEY, 'dark');
    window.dispatchEvent(new StorageEvent('storage', { key: LOOK_KEY }));
    expect(html()).toHaveClass('dark');
    stop();
    phone.switchTo(false);
  });

  it('tells React when it changes', () => {
    device(false);
    function Shows() {
      const { choice, look } = useLook();
      return <p>{choice} {look}</p>;
    }
    render(<Shows />);
    expect(screen.getByText('system dark')).toBeInTheDocument();
    act(() => setLookChoice('light'));
    expect(screen.getByText('light light')).toBeInTheDocument();
  });
});

describe('Settings > Appearance', () => {
  it('offers System, Light and Dark, and changes the look at once', async () => {
    device(false);
    render(<AppearanceSettings />);
    expect(screen.getByRole('heading', { name: 'Appearance' })).toBeInTheDocument();
    expect(screen.getByText('Dark now')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /System/ })).toBeChecked();
    await userEvent.setup().click(screen.getByRole('radio', { name: 'Light' }));
    expect(screen.getByRole('radio', { name: 'Light' })).toBeChecked();
    expect(html()).toHaveClass('light');
    expect(screen.getByText('Light now')).toBeInTheDocument();
    expect(window.localStorage.getItem(LOOK_KEY)).toBe('light');
  });
});

describe('the look before the page draws (public/look.js)', () => {
  const boot = read('public/look.js');
  const run = (search = '') => {
    window.history.replaceState(null, '', `/${search}`);
    new Function(boot)();
  };

  it('follows the device, or the choice kept in this browser', () => {
    device(true);
    run();
    expect(html()).toHaveClass('light');
    expect(document.querySelector('link[rel="manifest"]')).toHaveAttribute('href', 'manifest-light.webmanifest');
    window.localStorage.setItem(LOOK_KEY, 'dark');
    run();
    expect(html()).toHaveClass('dark');
    expect(html().style.colorScheme).toBe('dark');
    expect(document.querySelector('meta[name="theme-color"]')).toHaveAttribute('content', '#18181b');
  });

  it('takes the phone app’s look from the address and keeps it for the page view', () => {
    device(false);
    window.localStorage.setItem(LOOK_KEY, 'dark');
    run('?in_app=1&look=light');
    expect(html()).toHaveClass('light');
    expect(window.sessionStorage.getItem(APP_LOOK_KEY)).toBe('light');
    run();
    expect(html()).toHaveClass('light');
    // Only the app's own pass sets it.
    window.sessionStorage.clear();
    run('?look=light');
    expect(html()).toHaveClass('dark');
  });

  it('runs from index.html, before the page’s own code, with the icons for each look', () => {
    const page = read('index.html');
    expect(page).toContain('<script src="/look.js"></script>\n  </head>');
    expect(page).toContain('href="/favicon-32.png" type="image/png" sizes="32x32" media="(prefers-color-scheme: dark)"');
    expect(page).toContain('href="/favicon-light-32.png" type="image/png" sizes="32x32" media="(prefers-color-scheme: light)"');
    expect(read('public/favicon.svg')).toContain('@media (prefers-color-scheme: light)');
  });

  it('leaves the app’s look out of the page’s address', () => {
    const history = { state: null, replaceState: vi.fn() };
    noteInApp({ search: '?x=1&in_app=1&look=light', pathname: '/settings', hash: '' }, history);
    expect(history.replaceState).toHaveBeenCalledWith(null, '', '/settings?x=1');
  });
});

describe('icons', () => {
  const pixel = (px, size, x, y) => [...px.subarray((y * size + x) * 4, (y * size + x) * 4 + 4)];
  const hex = (h) => [1, 3, 5].map((i) => Number.parseInt(h.slice(i, i + 2), 16));

  it('draws the mark in each look: tile, pages and the play button cut out', () => {
    const size = 64;
    for (const look of Object.values(LOOKS)) {
      const px = draw(size, { look });
      expect(pixel(px, size, 32, 4)).toEqual([...hex(look.tile), 255]); // the tile
      expect(pixel(px, size, 12, 43)).toEqual([...hex(look.book), 255]); // a page
      expect(pixel(px, size, 42, 33)).toEqual([...hex(look.tile), 255]); // the play button
      expect(pixel(px, size, 0, 0)[3]).toBe(0); // a rounded corner
    }
  });

  it('has every icon index.html and the manifests name, dark and light', () => {
    const files = plan().map(([name]) => name);
    expect(files).toEqual(expect.arrayContaining(['favicon-light-32.png', 'apple-touch-icon-light.png', 'icon-maskable-light-512.png']));
    for (const name of files) expect(fs.existsSync(path.join(FRONTEND, 'public', name))).toBe(true);
    for (const manifest of ['manifest.webmanifest', 'manifest-light.webmanifest']) {
      const named = JSON.parse(read(`public/${manifest}`));
      // From where the manifest is, so a URL base (/bookend/) works too.
      expect([named.start_url, named.scope]).toEqual(['./', './']);
      for (const icon of named.icons) expect(files).toContain(icon.src);
    }
    expect(JSON.parse(read('public/manifest-light.webmanifest')).icons[0].src).toBe('icon-light-192.png');
  });
});
