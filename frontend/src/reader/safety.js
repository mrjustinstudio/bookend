// What a book may not do in the reader (pages/Reader.jsx). The page's own
// rules (the server's Content-Security-Policy) already stop a book's
// scripts; these stop them again, so a copy served without those rules (the
// dev server, a proxy that drops them) is still safe:
// 1. no script file of the book is loaded (blockScriptFiles),
// 2. no script is left inside its pages: <script>, on...= and javascript:
//    links are taken out as each page loads (withoutScripts),
// 3. a link to another site opens on its own, with no way back to Bookend,
//    and only an http(s) one (outsideLink).

const PAGES = new Set(['application/xhtml+xml', 'text/html', 'image/svg+xml']);
const LINKS = ['href', 'src', 'action', 'formaction', 'xlink:href', 'data'];

export function withoutScripts(text, type) {
  if (typeof text !== 'string' || !PAGES.has(type)) return text;
  const doc = new DOMParser().parseFromString(text, type);
  if (type !== 'text/html' && doc.getElementsByTagName('parsererror').length) return text;
  let changed = false;
  for (const el of [...doc.getElementsByTagName('*')]) {
    if (el.localName === 'script') {
      el.remove();
      changed = true;
      continue;
    }
    for (const a of [...el.attributes]) {
      const name = a.name.toLowerCase();
      const scripted = name.startsWith('on') || (LINKS.includes(name) && /^\s*(javascript|vbscript|data:text\/html)/i.test(a.value));
      if (scripted) {
        el.removeAttributeNode(a);
        changed = true;
      }
    }
  }
  if (!changed) return text;
  if (type === 'text/html') return `<!DOCTYPE html>\n${doc.documentElement.outerHTML}`;
  return new XMLSerializer().serializeToString(doc);
}

export function blockScriptFiles(target) {
  target.addEventListener('load', (e) => {
    if (e.detail && e.detail.isScript) e.detail.allow = false;
  });
  target.addEventListener('data', (e) => {
    const d = e.detail;
    if (d && PAGES.has(d.type)) d.data = Promise.resolve(d.data).then((text) => withoutScripts(text, d.type));
  });
}

export function outsideLink(href) {
  try {
    const url = new URL(href);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}
