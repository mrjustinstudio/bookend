import { render } from '@testing-library/react';
import { createElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from './api.js';
import { readBase, setBase, withBase } from './base.js';
import { Cover } from './components/BookCard.jsx';
import { withWidth } from './format.js';
import { pageUrl } from './pages/ComicReader.jsx';

// Bookend under a URL base (the server's BOOKEND_URL_BASE, like /bookend):
// the page says <base href="/bookend/"> and every address the browser asks
// for starts there.

const page = (href) => {
  const doc = document.implementation.createHTMLDocument('');
  if (href !== null) {
    const base = doc.createElement('base');
    base.setAttribute('href', href);
    doc.head.append(base);
  }
  return doc;
};

afterEach(() => {
  setBase('');
  vi.unstubAllGlobals();
});

describe('the base the page names', () => {
  it.each([
    [null, ''],
    ['/', ''],
    ['/bookend/', '/bookend'],
    ['/bookend', '/bookend'],
    ['/books/bookend/', '/books/bookend'],
    // Only a path on this site counts.
    ['https://elsewhere.example/', ''],
    ['//elsewhere.example/', ''],
  ])('<base href=%j> is %j', (href, base) => {
    expect(readBase(page(href))).toBe(base);
  });
});

describe('addresses under the base', () => {
  it('leaves everything alone at the root', () => {
    expect(withBase('/api/items/1/cover')).toBe('/api/items/1/cover');
    expect(withWidth('/api/items/1/cover?v=2', 200)).toBe('/api/items/1/cover?v=2&width=200');
  });

  it("puts the base in front of Bookend's own addresses only", () => {
    setBase('/bookend');
    expect(withBase('/api/items/1/cover')).toBe('/bookend/api/items/1/cover');
    expect(withBase('/privacy')).toBe('/bookend/privacy');
    for (const other of ['https://covers.example/1.jpg', '//covers.example/1.jpg', 'blob:abc', 'data:image/png;base64,x', '', null, undefined]) {
      expect(withBase(other)).toBe(other);
    }
  });

  it('covers, comic pages and API calls ask under the base', async () => {
    setBase('/bookend');
    expect(withWidth('/api/items/1/cover?v=2', 200)).toBe('/bookend/api/items/1/cover?v=2&width=200');
    expect(pageUrl('ch1', 3)).toBe('/bookend/api/comics/chapters/ch1/pages/3');
    const { container } = render(createElement(Cover, { src: '/api/items/1/cover', title: 'A book', width: 100 }));
    expect(container.querySelector('img')).toHaveAttribute('src', '/bookend/api/items/1/cover?width=100');

    const fetch = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ user: null }) }));
    vi.stubGlobal('fetch', fetch);
    await api('/auth/status');
    expect(fetch.mock.calls[0][0]).toBe('/bookend/api/auth/status');
  });
});
