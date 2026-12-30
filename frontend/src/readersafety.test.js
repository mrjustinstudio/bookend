import { describe, expect, it } from 'vitest';
import { blockScriptFiles, outsideLink, withoutScripts } from './reader/safety.js';

const XHTML = 'application/xhtml+xml';
const page = (body) =>
  `<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>p</title></head><body>${body}</body></html>`;

describe("a book's pages lose their scripts", () => {
  it('takes out script elements, on... attributes and javascript: links', () => {
    const out = withoutScripts(
      page(
        '<p onclick="steal()">Hi <a href="javascript:steal()">x</a> <a href="https://example.com/">ok</a></p>' +
          '<script>steal()</script><script src="/assets/app.js"></script><img src="x.png" onerror="steal()"/>',
      ),
      XHTML,
    );
    expect(out).not.toMatch(/steal|<script|onclick|onerror|javascript:/);
    expect(out).toContain('href="https://example.com/"');
    expect(out).toContain('src="x.png"');
    expect(out).toContain('Hi ');
  });

  it('cleans SVG and HTML pages too, and leaves a clean page as it was', () => {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" onload="steal()"><script>steal()</script><rect width="1" height="1"/></svg>';
    expect(withoutScripts(svg, 'image/svg+xml')).not.toMatch(/steal/);
    expect(withoutScripts('<html><body><b onmouseover="steal()">b</b></body></html>', 'text/html')).not.toMatch(/steal/);
    const clean = page('<p>Nothing to take out.</p>');
    expect(withoutScripts(clean, XHTML)).toBe(clean);
    expect(withoutScripts('body { color: red }', 'text/css')).toBe('body { color: red }');
  });

  it("refuses the book's script files and cleans each page as it loads", async () => {
    const target = new EventTarget();
    blockScriptFiles(target);
    const script = new CustomEvent('load', { detail: { isScript: true, allow: true } });
    target.dispatchEvent(script);
    expect(script.detail.allow).toBe(false);
    const style = new CustomEvent('load', { detail: { isScript: false, allow: true } });
    target.dispatchEvent(style);
    expect(style.detail.allow).toBe(true);
    const data = new CustomEvent('data', { detail: { data: page('<script>steal()</script><p>x</p>'), type: XHTML } });
    target.dispatchEvent(data);
    expect(await data.detail.data).not.toMatch(/steal/);
  });
});

describe('links to other sites', () => {
  it('opens only http and https addresses', () => {
    expect(outsideLink('https://example.com/a?b=1')).toBe('https://example.com/a?b=1');
    expect(outsideLink('http://example.com')).toBe('http://example.com/');
    for (const bad of ['javascript:alert(1)', 'data:text/html,<b>x</b>', 'tel:123', 'myapp://open', 'not a link', undefined]) {
      expect(outsideLink(bad)).toBeNull();
    }
  });
});
