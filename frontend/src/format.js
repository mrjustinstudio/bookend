// Small text helpers shared by the pages.

export function formatDuration(seconds) {
  const s = Math.round(seconds || 0);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h && m) return `${h} h ${m} min`;
  if (h) return `${h} h`;
  return `${m} min`;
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
  if (p.finished) return 'Finished';
  const listened = Math.round((p.fraction || 0) * 100);
  const read = Math.round((p.ebook_fraction || 0) * 100);
  if (listened >= read && listened > 0) return `${listened}% listened`;
  if (read > 0) return `${read}% read`;
  return null;
}

// Audiobookshelf descriptions often hold HTML; show them as plain text.
export function plainText(html) {
  return (html || '')
    .replace(/<\s*br\s*\/?>/gi, '\n')
    .replace(/<\/p>/gi, '\n\n')
    .replace(/<[^>]*>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

export function withWidth(url, width) {
  if (!url) return url;
  return `${url}${url.includes('?') ? '&' : '?'}width=${width}`;
}

// "5 minutes ago" for a time in seconds since 1970.
export function ago(seconds, now = Date.now() / 1000) {
  const s = Math.max(0, now - seconds);
  for (const [size, name] of [
    [86400, 'day'],
    [3600, 'hour'],
    [60, 'minute'],
  ]) {
    const n = Math.floor(s / size);
    if (n >= 1 && s >= 120) return `${n} ${name}${n === 1 ? '' : 's'} ago`;
  }
  return 'just now';
}

// --- the book page's Details list -------------------------------------------

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
  'October', 'November', 'December'];

// 3.5 MB, for a size in bytes (null when not known).
export function formatSize(bytes) {
  let n = Number(bytes) || 0;
  if (n <= 0) return null;
  const units = ['bytes', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000;
    i += 1;
  }
  return i === 0 ? `${n} bytes` : `${n >= 100 ? Math.round(n) : n.toFixed(1)} ${units[i]}`;
}

// "June 1, 1973", "June 1973" or "1973", from the book's published date or year.
export function formatPublished(book) {
  const m = String(book.published_date || '').match(/^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?/);
  if (m) {
    const month = m[2] && MONTHS[Number(m[2]) - 1];
    if (month && m[3] && Number(m[3])) return `${month} ${Number(m[3])}, ${m[1]}`;
    return month ? `${month} ${m[1]}` : m[1];
  }
  return book.published_year ? String(book.published_year) : null;
}

// "December 2, 2026", for a time in milliseconds since 1970.
export function formatDay(ms) {
  if (!ms) return null;
  const d = new Date(Number(ms));
  if (Number.isNaN(d.getTime())) return null;
  return `${MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
}

// What's known about a book, as [label, words] pairs; nothing is listed
// empty. `skip` leaves out labels the page already shows elsewhere.
export function bookDetails(book, skip = []) {
  const list = (items) => (items || []).filter((x) => typeof x === 'string' && x.trim()).join(', ');
  const series = (book.series_list || []).map((s) => (s.sequence ? `${s.name} #${s.sequence}` : s.name));
  const ebook = book.ebook
    ? [(book.ebook.format || '').toUpperCase(), formatSize(book.ebook.size)].filter(Boolean).join(', ')
    : null;
  return [
    ['Series', list(series)],
    ['Read by', list(book.narrators)],
    ['Published', formatPublished(book)],
    ['Publisher', book.publisher],
    ['Language', book.language],
    ['Genres', list(book.genres)],
    ['Tags', list(book.tags)],
    ['ISBN', book.isbn],
    ['Length', book.has_audio && book.duration ? formatDuration(book.duration) : null],
    ['Size', book.has_audio ? formatSize(book.size) : null],
    ['Ebook', ebook],
    ['Added', formatDay(book.added_at)],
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
