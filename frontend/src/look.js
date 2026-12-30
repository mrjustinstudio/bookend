// The look of Bookend's own pages: light or dark. (A book's page has its own
// themes, under Settings > Reading.)
//
// Each browser keeps its own choice: System (the default) follows the device's
// light or dark setting, or Light, or Dark. Inside the phone apps the app's
// choice wins: it opens pages with ?look=light or ?look=dark, kept for as long
// as that page view is open.
//
// public/look.js sets the look before the page first draws, so it never flashes
// the wrong one; this file keeps it right afterwards and runs the Settings choice.
// Both use the same names below.
import { useSyncExternalStore } from 'react';
import { N, labels } from './i18n.js';

export const LOOK_KEY = 'bookend.look';
export const APP_LOOK_KEY = 'bookend.appLook';
// Each choice's label and help come out translated when read.
export const LOOK_CHOICES = [
  labels({ value: 'system', label: N('System'), help: N('Follows this device’s light or dark setting, and switches when it does.') }),
  labels({ value: 'light', label: N('Light') }),
  labels({ value: 'dark', label: N('Dark') }),
];
const LIGHT_QUERY = '(prefers-color-scheme: light)';

const listeners = new Set();
const tell = () => listeners.forEach((fn) => fn());

function read(storage, key) {
  try {
    return window[storage].getItem(key);
  } catch {
    return null;
  }
}

// What this browser picked: system, light or dark.
export function lookChoice() {
  const saved = read('localStorage', LOOK_KEY);
  return saved === 'light' || saved === 'dark' ? saved : 'system';
}

// The phone app's look for this page view, or null outside the app.
export function appLook() {
  const look = read('sessionStorage', APP_LOOK_KEY);
  return look === 'light' || look === 'dark' ? look : null;
}

function systemIsLight() {
  return Boolean(window.matchMedia && window.matchMedia(LIGHT_QUERY).matches);
}

// The look in use: light or dark.
export function currentLook() {
  const choice = appLook() || lookChoice();
  if (choice === 'light' || choice === 'dark') return choice;
  return systemIsLight() ? 'light' : 'dark';
}

// Puts the look on the page: the class the colours hang on, the browser's own
// controls (scrollbars, date pickers) and the colour of its bar.
export function applyLook(doc = document) {
  const look = currentLook();
  const root = doc.documentElement;
  root.classList.toggle('light', look === 'light');
  root.classList.toggle('dark', look === 'dark');
  root.style.colorScheme = look;
  const bar = doc.querySelector('meta[name="theme-color"]');
  if (bar) bar.setAttribute('content', look === 'light' ? '#ffffff' : '#18181b');
  const manifest = doc.querySelector('link[rel="manifest"]');
  if (manifest) manifest.setAttribute('href', look === 'light' ? 'manifest-light.webmanifest' : 'manifest.webmanifest');
  const touch = doc.querySelector('link[rel="apple-touch-icon"]');
  if (touch) touch.setAttribute('href', look === 'light' ? 'apple-touch-icon-light.png' : 'apple-touch-icon.png');
  return look;
}

export function setLookChoice(choice) {
  try {
    if (choice === 'light' || choice === 'dark') window.localStorage.setItem(LOOK_KEY, choice);
    else window.localStorage.removeItem(LOOK_KEY);
  } catch {
    // no storage: the look still changes for this visit
  }
  applyLook();
  tell();
}

// Keeps the look right while the page is open: when the device switches
// between light and dark, and when another tab changes the choice.
export function watchLook() {
  applyLook();
  const media = window.matchMedia ? window.matchMedia(LIGHT_QUERY) : null;
  const changed = () => {
    applyLook();
    tell();
  };
  const fromTab = (e) => {
    if (e.key === LOOK_KEY) changed();
  };
  media?.addEventListener?.('change', changed);
  window.addEventListener('storage', fromTab);
  return () => {
    media?.removeEventListener?.('change', changed);
    window.removeEventListener('storage', fromTab);
  };
}

function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// { choice, look }: what's picked and what's showing, kept up to date.
export function useLook() {
  const choice = useSyncExternalStore(subscribe, lookChoice, () => 'system');
  const look = useSyncExternalStore(subscribe, currentLook, () => 'dark');
  return { choice, look, inApp: appLook() !== null };
}
