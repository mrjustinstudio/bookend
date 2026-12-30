// Small text helpers shared by the pages.

import { withBase } from './base.js';
import { N, dateLocale, t, tp } from './i18n.js';

export function formatDuration(seconds) {
  const s = Math.round(seconds || 0);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h && m) return t('{hours} h {minutes} min', { hours: h, minutes: m });
  if (h) return t('{hours} h', { hours: h });
  return t('{minutes} min', { minutes: m });
}

// 1:05:09 or 5:09, for chapter starts.
export function formatClock(seconds) {
  const s = Math.floor(seconds || 0);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

// How far along someone is, as one number from 0 to 1 (listening or reading, whichever is further).
export function progressFraction(progress) {
  if (!progress) return 0;
  if (progress.finished) return 1;
  return Math.max(progress.fraction || 0, progress.ebook_fraction || 0);
}

export function progressLabel(book) {
  const p = book.progress;
  if (!p) return null;
  if (p.finished) return t('Finished');
  const listened = Math.round((p.fraction || 0) * 100);
  const read = Math.round((p.ebook_fraction || 0) * 100);
  if (listened >= read && listened > 0) return t('{percent}% listened', { percent: listened });
  if (read > 0) return t('{percent}% read', { percent: read });
  return null;
}

const ENTITIES = { '&nbsp;': ' ', '&quot;': '"', '&#39;': "'", '&lt;': '<', '&gt;': '>', '&amp;': '&' };
const ENTITY = /&(?:nbsp|quot|#39|lt|gt|amp);/g;

// Audiobookshelf descriptions often hold HTML; show them as plain text. One pass
// from start to end: each tag is dropped (<br> and </p> become line breaks) and
// the few entities between tags are turned back as they're met, so nothing is
// turned back twice ("&amp;lt;" stays "&lt;") and a tag never comes out of
// what's left. A "<" with no ">" after it is kept as text. React shows the
// result as text either way.
export function plainText(html) {
  const s = html || '';
  let out = '';
  let at = 0;
  while (at < s.length) {
    const open = s.indexOf('<', at);
    const close = open === -1 ? -1 : s.indexOf('>', open);
    out += (close === -1 ? s.slice(at) : s.slice(at, open)).replace(ENTITY, (e) => ENTITIES[e]);
    if (close === -1) break;
    const tag = s.slice(open + 1, close).trim().toLowerCase();
    if (/^br\s*\/?$/.test(tag)) out += '\n';
    else if (/^\/p\s*$/.test(tag)) out += '\n\n';
    at = close + 1;
  }
  return out.replace(/\n{3,}/g, '\n\n').trim();
}

export function withWidth(url, width) {
  if (!url) return url;
  return withBase(`${url}${url.includes('?') ? '&' : '?'}width=${width}`);
}

// "5 minutes ago" for a time in seconds since 1970.
export function ago(seconds, now = Date.now() / 1000) {
  const s = Math.max(0, now - seconds);
  for (const [size, words] of [
    [86400, (n) => tp(n, '{n} day ago', '{n} days ago')],
    [3600, (n) => tp(n, '{n} hour ago', '{n} hours ago')],
    [60, (n) => tp(n, '{n} minute ago', '{n} minutes ago')],
  ]) {
    const n = Math.floor(s / size);
    if (n >= 1 && s >= 120) return words(n);
  }
  return t('just now');
}

// --- the book page's Details list -------------------------------------------

const MONTHS = [N('January'), N('February'), N('March'), N('April'), N('May'), N('June'), N('July'), N('August'),
  N('September'), N('October'), N('November'), N('December')];

// A date in words: "June 1, 1973", or "June 1973" with no day (as in the phone app).
const dayDate = (month, day, year) => t('{month} {day}, {year}', { month: t(month), day, year });
const monthDate = (month, year) => t('{month} {year}', { month: t(month), year });

// 3.5 MB, for a size in bytes (null when not known).
export function formatSize(bytes) {
  let n = Number(bytes) || 0;
  if (n <= 0) return null;
  const units = [N('{n} bytes'), N('{n} KB'), N('{n} MB'), N('{n} GB'), N('{n} TB')];
  let i = 0;
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000;
    i += 1;
  }
  return t(units[i], { n: i === 0 ? n : n >= 100 ? Math.round(n) : n.toFixed(1) });
}

// "June 1, 1973", "June 1973" or "1973", from the book's published date or year.
export function formatPublished(book) {
  const m = String(book.published_date || '').match(/^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?/);
  if (m) {
    const month = m[2] && MONTHS[Number(m[2]) - 1];
    if (month && m[3] && Number(m[3])) return dayDate(month, Number(m[3]), m[1]);
    return month ? monthDate(month, m[1]) : m[1];
  }
  return book.published_year ? String(book.published_year) : null;
}

// "December 2, 2026", for a time in milliseconds since 1970.
export function formatDay(ms) {
  if (!ms) return null;
  const d = new Date(Number(ms));
  if (Number.isNaN(d.getTime())) return null;
  return dayDate(MONTHS[d.getMonth()], d.getDate(), d.getFullYear());
}

// What's known about a book, as [label, words] pairs; nothing is listed
// empty. `skip` leaves out labels the page already shows elsewhere. The
// labels stay English here (skip and detailParts go by them): the page shows
// each one with t(label).
export function bookDetails(book, skip = []) {
  const list = (items) => (items || []).filter((x) => typeof x === 'string' && x.trim()).join(', ');
  const series = (book.series_list || []).map((s) => (s.sequence ? `${s.name} #${s.sequence}` : s.name));
  const ebook = book.ebook
    ? [(book.ebook.format || '').toUpperCase(), formatSize(book.ebook.size)].filter(Boolean).join(', ')
    : null;
  return [
    [N('Series'), list(series)],
    [N('Read by'), list(book.narrators)],
    [N('Published'), formatPublished(book)],
    [N('Publisher'), book.publisher],
    [N('Language'), book.language],
    [N('Genres'), list(book.genres)],
    [N('Tags'), list(book.tags)],
    ['ISBN', book.isbn],
    [N('Length'), book.has_audio && book.duration ? formatDuration(book.duration) : null],
    [N('Size'), book.has_audio ? formatSize(book.size) : null],
    [N('Ebook'), ebook],
    [N('Added'), formatDay(book.added_at)],
  ].filter(([label, words]) => words && !skip.includes(label));
}

// Where a detail's list of books lives: every book with that narrator,
// publisher, genre, tag, language, year, series or author.
export function browsePath(field, value) {
  return `/browse?${new URLSearchParams({ field, value: String(value) })}`;
}

// The same details as bookDetails, each split into the parts a reader can
// open: [label, [{ text, field, value }]]; a part with no field is plain.
export function detailParts(book, skip = []) {
  const words = (field, items) =>
    (items || []).filter((x) => typeof x === 'string' && x.trim()).map((x) => ({ text: x, field, value: x }));
  const year = book.published_year && /^\d{4}$/.test(String(book.published_year)) ? String(book.published_year) : null;
  const parts = {
    Series: (book.series_list || []).map((s) => ({
      text: s.sequence ? `${s.name} #${s.sequence}` : s.name, field: 'series', value: s.name,
    })),
    'Read by': words('narrator', book.narrators),
    Published: year ? [{ text: formatPublished(book), field: 'year', value: year }] : null,
    Publisher: book.publisher ? [{ text: book.publisher, field: 'publisher', value: book.publisher }] : null,
    Language: book.language ? [{ text: book.language, field: 'language', value: book.language }] : null,
    Genres: words('genre', book.genres),
    Tags: words('tag', book.tags),
  };
  return bookDetails(book, skip).map(([label, text]) => [label, parts[label] && parts[label].length ? parts[label] : [{ text }]]);
}

// Which chapter someone listening has reached (its index), or -1.
export function currentChapter(book) {
  const p = book.progress;
  const chapters = book.chapters || [];
  if (!book.has_audio || !p || p.finished || !(p.current_time > 0) || !chapters.length) return -1;
  let at = -1;
  chapters.forEach((c, i) => {
    if (p.current_time >= (c.start || 0)) at = i;
  });
  return at;
}

// A day the way every one of our apps writes it: "Dec 29, 2026" (DESIGN-RULES A2.4).
export function shortDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString(dateLocale(), { month: 'short', day: 'numeric', year: 'numeric' });
}

// "Dec 29, 2026, 1:04 PM"; within the last day, "2 hours ago".
export function dayAndTime(seconds, now = Date.now() / 1000) {
  if (!seconds) return '';
  if (now - seconds < 86400) return ago(seconds, now);
  return new Date(seconds * 1000).toLocaleString(dateLocale(), {
    month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit',
  });
}
