import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api.js';
import { N, labels, t } from '../i18n.js';

// How the readers look, as the server's defaults have it. The Settings page
// and the reader's settings panel (the gear) change them; they're saved with
// the account.
export const READER_DEFAULTS = {
  font: 'book',
  text_size: 100,
  line_spacing: 1.5,
  margins: 'medium',
  theme: 'dark',
  warmth: 0,
  dim: 0,
  layout: 'pages',
  comic_fit: 'screen',
  comic_direction: 'auto',
  comic_spread: 'auto',
};

// What the reader's settings panel changes: all of the reader settings. With
// "Just on this device" ticked these are kept in this browser (or this
// phone's app) instead of the account, and win over the account's own.
export const DEVICE_KEY = 'bookend.reader.thisDevice';
// The choices the server takes for each setting (services/settings.py).
export const CHOICES = {
  font: ['book', 'serif', 'sans'],
  margins: ['small', 'medium', 'large'],
  theme: ['light', 'sepia', 'dark', 'black', 'eink', 'night'],
  layout: ['pages', 'scroll'],
  comic_fit: ['screen', 'width', 'height'],
  comic_direction: ['auto', 'ltr', 'rtl'],
  comic_spread: ['auto', 'single', 'double'],
};
// Lowest, highest, and the step values are rounded to.
export const RANGES = { text_size: [70, 250, 1], line_spacing: [1, 2.5, 0.05], warmth: [0, 100, 1], dim: [0, 80, 1] };
export const LOOK_KEYS = [...Object.keys(CHOICES), ...Object.keys(RANGES)];
const SAVE_AFTER_MS = 600;

// Only reader settings, and only values the server would take.
export function pickLooks(values) {
  const out = {};
  if (!values || typeof values !== 'object') return out;
  for (const [key, allowed] of Object.entries(CHOICES)) {
    if (allowed.includes(values[key])) out[key] = values[key];
  }
  for (const [key, [low, high, step]] of Object.entries(RANGES)) {
    const raw = values[key];
    const n = Number(raw);
    if (raw !== undefined && raw !== null && raw !== '' && Number.isFinite(n)) {
      const stepped = Math.round(Math.min(high, Math.max(low, n)) / step) * step;
      out[key] = Number(stepped.toFixed(2));
    }
  }
  return out;
}

export function readDeviceLooks() {
  try {
    const raw = window.localStorage.getItem(DEVICE_KEY);
    return raw ? pickLooks(JSON.parse(raw)) : null;
  } catch {
    return null;
  }
}

export function writeDeviceLooks(looks) {
  try {
    if (looks) window.localStorage.setItem(DEVICE_KEY, JSON.stringify(pickLooks(looks)));
    else window.localStorage.removeItem(DEVICE_KEY);
  } catch {
    // private browsing: the change still shows, it just isn't kept
  }
}

/**
 * The person's reader settings (the defaults until, or unless, they load),
 * with this device's own looks on top when it has them.
 * - change(patch): shows at once; saved to this device, or to the account a
 *   moment later (so dragging a slider sends one save, not dozens).
 * - setThisDeviceOnly(on): keep the looks on this device only, or go back to
 *   the account's.
 */
export function useReaderSettings() {
  const [account, setAccount] = useState(READER_DEFAULTS);
  const [device, setDevice] = useState(readDeviceLooks);
  const [saveError, setSaveError] = useState(null);
  // Whether the account's own settings have come (or couldn't): until then
  // the defaults stand in, which can show a different page layout.
  const [loaded, setLoaded] = useState(false);
  const pending = useRef(null);
  const timer = useRef(null);

  useEffect(() => {
    let live = true;
    api('/me/settings')
      .then((r) => {
        // A change made while this loaded still wins.
        if (live && r && r.reader) setAccount({ ...READER_DEFAULTS, ...r.reader, ...(pending.current || {}) });
      })
      .catch(() => {})
      .finally(() => live && setLoaded(true));
    return () => {
      live = false;
    };
  }, []);

  const flush = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const reader = pending.current;
    pending.current = null;
    if (!reader) return;
    api('/me/settings', { method: 'PATCH', body: { reader } })
      .then(() => setSaveError(null))
      .catch((e) => setSaveError(e.message || t('Couldn’t save that.')));
  }, []);

  // Whatever is still waiting is saved when the reader closes.
  useEffect(() => flush, [flush]);

  const change = useCallback(
    (patch) => {
      const looks = pickLooks(patch);
      if (device) {
        const next = { ...device, ...looks };
        setDevice(next);
        writeDeviceLooks(next);
        return;
      }
      setAccount((a) => ({ ...a, ...looks }));
      pending.current = { ...(pending.current || {}), ...looks };
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(flush, SAVE_AFTER_MS);
    },
    [device, flush],
  );

  const settings = useMemo(() => (device ? { ...account, ...device } : account), [account, device]);

  const setThisDeviceOnly = useCallback(
    (on) => {
      if (on) {
        const looks = pickLooks(settings);
        setDevice(looks);
        writeDeviceLooks(looks);
      } else {
        setDevice(null);
        writeDeviceLooks(null);
      }
    },
    [settings],
  );

  return { settings, change, thisDevice: Boolean(device), setThisDeviceOnly, saveError, loaded };
}

// Which way pages go: right to left for manga unless the person chose.
// The page order: the series' own (chosen per series, "ltr" or "rtl") wins
// over the reader setting, whose Auto means right to left for manga.
export function rightToLeft(direction, manga, seriesDirection = 'auto') {
  if (seriesDirection === 'rtl' || seriesDirection === 'ltr') return seriesDirection === 'rtl';
  return direction === 'rtl' || (direction === 'auto' && Boolean(manga));
}

// The page order choices for one series: [value, words], the words translated when read.
export const SERIES_DIRECTIONS = [
  labels(['auto', N('My setting')]), labels(['ltr', N('Left to right')]), labels(['rtl', N('Right to left')]),
];

// Saves a series' page order for this person ("auto": back to the reader setting).
export function saveSeriesDirection(seriesId, direction) {
  return api(`/comics/series/${seriesId}/direction`, { method: 'PUT', body: { direction } });
}

// A tap at x in a box of this width: 'back', 'forward' or 'menu' (middle).
export function tapZone(x, width, rtl) {
  if (!width) return 'forward';
  const third = width / 3;
  if (x < third) return rtl ? 'forward' : 'back';
  if (x > 2 * third) return rtl ? 'back' : 'forward';
  return 'menu';
}
