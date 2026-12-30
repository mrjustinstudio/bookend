import { N, labels } from '../i18n.js';
import { pickLooks } from './settings.js';

// Named reading presets: each sets how a book looks in one tap. Changing
// anything afterwards makes it "Custom", which this device remembers so a
// preset can be tried and the reader's own mix brought back. Each label and
// note comes out translated when read.
export const PRESETS = [
  labels({
    id: 'paper', label: N('Paper'), note: N('Black on white, serif'),
    values: { theme: 'light', font: 'serif', text_size: 100, line_spacing: 1.5, margins: 'medium', warmth: 0, dim: 0 },
  }),
  labels({
    id: 'sepia', label: N('Sepia'), note: N('Warm paper, serif'),
    values: { theme: 'sepia', font: 'serif', text_size: 100, line_spacing: 1.6, margins: 'medium', warmth: 10, dim: 0 },
  }),
  labels({
    id: 'dark', label: N('Dark'), note: N('Light grey on charcoal'),
    values: { theme: 'dark', font: 'book', text_size: 100, line_spacing: 1.5, margins: 'medium', warmth: 0, dim: 0 },
  }),
  labels({
    id: 'night', label: N('Night'), note: N('Amber on black, for bed'),
    values: { theme: 'night', font: 'sans', text_size: 110, line_spacing: 1.6, margins: 'medium', warmth: 30, dim: 20 },
  }),
  labels({
    id: 'black', label: N('Black'), note: N('For OLED screens'),
    values: { theme: 'black', font: 'sans', text_size: 100, line_spacing: 1.5, margins: 'medium', warmth: 0, dim: 0 },
  }),
  labels({
    id: 'eink', label: N('E-Ink'), note: N('Pure black on white, still'),
    values: { theme: 'eink', font: 'serif', text_size: 110, line_spacing: 1.5, margins: 'medium', warmth: 0, dim: 0 },
  }),
  labels({
    id: 'contrast', label: N('High contrast'), note: N('Big, plain, most contrast'),
    values: { theme: 'eink', font: 'sans', text_size: 130, line_spacing: 1.8, margins: 'small', warmth: 0, dim: 0 },
  }),
];

// What a preset sets (Turning pages isn't one of them).
export const PRESET_KEYS = Object.keys(PRESETS[0].values);
export const CUSTOM_KEY = 'bookend.reader.custom';

const same = (a, b) => (typeof b === 'number' ? Math.abs(Number(a) - b) < 0.001 : a === b);

// Which preset these settings are, or 'custom'.
export function presetFor(settings) {
  const found = PRESETS.find((p) => PRESET_KEYS.every((k) => same(settings[k], p.values[k])));
  return found ? found.id : 'custom';
}

// The reader's own mix, kept on this device.
export function readCustom() {
  try {
    const raw = window.localStorage.getItem(CUSTOM_KEY);
    const values = raw ? pickLooks(JSON.parse(raw)) : {};
    return PRESET_KEYS.every((k) => k in values) ? values : null;
  } catch {
    return null;
  }
}

export function keepCustom(settings) {
  const values = {};
  for (const k of PRESET_KEYS) values[k] = settings[k];
  try {
    window.localStorage.setItem(CUSTOM_KEY, JSON.stringify(pickLooks(values)));
  } catch {
    // private browsing: Custom just can't come back after a preset
  }
}
