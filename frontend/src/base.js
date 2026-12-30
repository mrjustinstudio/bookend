// Where Bookend sits on its server: '' at the root of the address, or a
// path like '/bookend' when a reverse proxy serves it there (the server's
// BOOKEND_URL_BASE). The server writes it into the page as <base href>
// (index.html has <base href="/">), so the web app's own files, its links and
// its router all start there.
//
// Addresses in the server's answers (covers, audio, book files) are from the
// root of Bookend, like /api/items/1/cover, because the phone apps put them
// after their server address. withBase() puts the base in front for the
// browser.

export function readBase(doc = typeof document === 'undefined' ? null : document) {
  const href = doc?.querySelector('base')?.getAttribute('href') || '/';
  // Only a path on this site counts; anything else is the root.
  if (!href.startsWith('/') || href.startsWith('//')) return '';
  return href.replace(/\/+$/, '');
}

let base = readBase();

export function getBase() {
  return base;
}

// For tests: as if the page had said <base href="{value}/">.
export function setBase(value) {
  base = value;
}

// An address from the root of Bookend (starting with one /) as the browser
// should ask for it. Other sites' addresses, and blob: and data: ones, pass
// as they are.
export function withBase(url) {
  if (!base || typeof url !== 'string' || !url.startsWith('/') || url.startsWith('//')) return url;
  return `${base}${url}`;
}
