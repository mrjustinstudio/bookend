// The ebook reader engine is foliate-js (MIT), served from /foliate/ as
// plain files: it's loaded only when someone opens a book.

import { withBase } from '../base.js';
import { N, labels } from '../i18n.js';

export const FOLIATE_URL = withBase('/foliate/view.js');

export async function loadFoliate() {
  await import(/* @vite-ignore */ FOLIATE_URL);
  if (!customElements.get('foliate-view')) throw new Error('foliate-view missing');
}

const FONTS = {
  book: null, // the book's own fonts
  serif: 'Georgia, "Iowan Old Style", "Times New Roman", serif',
  sans: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
};

// How each reading theme colours the page. Books get these; comics get the
// background around the page (their art keeps its own colours). Each label
// comes out translated when read.
export const THEMES = {
  light: labels({ label: N('Light'), bg: '#ffffff', fg: '#1a1a1a', link: '#1d4ed8', dark: false }),
  sepia: labels({ label: N('Sepia'), bg: '#f4ecd8', fg: '#5b4636', link: '#8a4b0f', dark: false }),
  dark: labels({ label: N('Dark'), bg: '#121212', fg: '#dddddd', link: '#7cc4ff', dark: true }),
  // True black: OLED screens leave those pixels off.
  black: labels({ label: N('Black'), bg: '#000000', fg: '#c8c8c8', link: '#7cc4ff', dark: true }),
  // Pure black on white with nothing that moves, for e-ink screens (and
  // anyone who wants the most contrast).
  eink: labels({ label: N('E-Ink'), bg: '#ffffff', fg: '#000000', link: '#000000', dark: false, still: true }),
  // Amber on black: almost no blue light, for reading in bed.
  night: labels({ label: N('Night'), bg: '#000000', fg: '#e0a04a', link: '#f2bd73', dark: true }),
};
export const THEME_NAMES = Object.keys(THEMES);

// Warmth (0 to 100) and Dim (0 to 80, percent) as see-through layers laid
// over the page: an amber one that multiplies (whites turn warm, blacks stay
// black) and a black one. Nothing inside the book changes.
export function tintLayers({ warmth = 0, dim = 0 } = {}) {
  const w = Math.min(100, Math.max(0, Number(warmth) || 0));
  const d = Math.min(80, Math.max(0, Number(dim) || 0));
  return {
    warmth: w ? { background: 'rgb(255, 150, 50)', mixBlendMode: 'multiply', opacity: (w / 100) * 0.5 } : null,
    dim: d ? { background: '#000000', opacity: d / 100 } : null,
  };
}

// Page edges, as foliate's paginator takes them.
const MARGINS = {
  small: { gap: '4%', width: '760px' },
  medium: { gap: '7%', width: '680px' },
  large: { gap: '12%', width: '580px' },
};

// The CSS put inside the book's pages for these reader settings.
export function bookStyles(s) {
  const theme = THEMES[s.theme] || THEMES.dark;
  const font = FONTS[s.font];
  return `
    html { color-scheme: ${theme.dark ? 'dark' : 'light'}; font-size: ${Number(s.text_size) || 100}% !important; }
    html, body { background: ${theme.bg} !important; color: ${theme.fg} !important; }
    a:link, a:visited { color: ${theme.link} !important; }${theme.still ? `
    a:link, a:visited { text-decoration: underline !important; }
    *, *::before, *::after { animation: none !important; transition: none !important; text-shadow: none !important; }` : ''}
    p, li, blockquote, dd, div { line-height: ${Number(s.line_spacing) || 1.5} !important; }
    ${font ? `body, p, li, blockquote, dd, div, span { font-family: ${font} !important; }` : ''}
    pre { white-space: pre-wrap !important; }
    img, svg { max-width: 100%; height: auto; }
  `;
}

// Settings the paginator takes as attributes. Page turns never slide (no
// "animated"), which E-Ink needs and every other theme keeps.
export function layoutAttributes(s) {
  const m = MARGINS[s.margins] || MARGINS.medium;
  return { flow: s.layout === 'scroll' ? 'scrolled' : 'paginated', gap: m.gap, 'max-inline-size': m.width, margin: '40px' };
}

// Where the reader should open, from the place saved in Audiobookshelf.
// EPUB-style books keep a CFI; PDFs keep a page number (as ABS's own
// PDF reader does).
export function startAt(place, fixedLayout) {
  const location = place && place.location;
  if (!location) return null;
  if (fixedLayout) {
    const page = Number.parseInt(location, 10);
    return Number.isFinite(page) && page > 0 ? page - 1 : null;
  }
  return String(location).startsWith('epubcfi(') ? location : null;
}

// What to save for a page turn in a PDF: the page number and how far in.
export function pdfPlace(index, pages) {
  const page = Math.max(0, Number(index) || 0) + 1;
  return { location: String(page), fraction: pages ? Math.min(1, page / pages) : 0 };
}
