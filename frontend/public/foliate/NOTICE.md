# Third-party code in this folder

Bookend's ebook reader uses these files as they are, with two changes (below). The browser loads
them only when someone opens an ebook.

Changed by Bookend (Dec 13, 2026): `paginator.js`, swipes. A clear sideways swipe (30 px or more,
more sideways than up or down) turns exactly one page, however slowly the finger lifts; foliate
alone turns only when the finger is still moving fast at the very end. Marked "Bookend:" in the
file (`snap`, `#onTouchStart`, `#onTouchEnd`).

Changed by Bookend (Dec 30, 2026): no inline styles. Bookend's page rules (its
Content-Security-Policy) allow styles only from Bookend's own files and blob: URLs, and a book's
pages inherit them. So:

- New file `restyle.js`. Before a book's page is written out, each `<style>` block becomes a
  `<link>` to a blob: style sheet in the same place (the same order in the cascade), and each
  `style` attribute is kept as `data-bookend-style`; as the page loads, `restoreStyles()` puts
  those back through the DOM (`el.style.cssText`), which the rules allow.
- `epub.js` and `mobi.js` call it on each page; `mobi.js`'s default blockquote sheet is a blob:
  file. `paginator.js` and `fixed-layout.js` restore the attributes on load.
- `paginator.js`: its own layout styles and the reader's book styles are adopted style sheets
  (`adoptedStyleSheets`), not `<style>` blocks. The "before" sheet sits in a CSS layer, so a
  book's own styles still win over it, as when it came first.
- `pdf.js` and `comic-book.js`: each page's styles are one blob: sheet, not a `<style>` block
  or `style` attribute.
- Not changed: `quote-image.js`, which Bookend never loads, and pdf.js's fallback `<style>` for
  fonts, used only by browsers without the Font Loading API (none current).
- The browser still logs a refusal while a book page is first read in memory (DOMParser), for
  each style block and attribute it holds. Nothing is shown from that copy, so it changes
  nothing.

Every change is marked "Bookend:" in its file.

## foliate-js

- Source: https://github.com/johnfactotum/foliate-js
- Commit: 78914aef4466
- License: MIT, in `LICENSE` here.
- Left out: source maps, tests, the demo reader (`reader.html`, `reader.js`, `ui/`) and build
  files.

## pdf.js (inside foliate-js, in `vendor/pdfjs/`)

- Source: https://github.com/mozilla/pdf.js, version 5.5.207, as built and copied into
  foliate-js at the commit above.
- License: Apache License 2.0, in `vendor/pdfjs/LICENSE` (taken from pdf.js's v5.5.207 tag,
  since foliate-js doesn't carry it) and in the header of `pdf.mjs`.
- `vendor/pdfjs/cmaps/` carries Adobe's license in `cmaps/LICENSE`.
- `vendor/pdfjs/standard_fonts/` carries the Foxit and Liberation font licenses
  (`LICENSE_FOXIT`, `LICENSE_LIBERATION`).

## Also inside foliate-js

- `vendor/zip.js`: a minified build of zip.js by Gildas Lormeau
  (https://github.com/gildas-lormeau/zip.js), BSD-3-Clause; its license is in
  `vendor/zip.js.LICENSE`.
- `vendor/fflate.js`: a minified build of fflate by Arjun Barrett (101arrowz,
  https://github.com/101arrowz/fflate), MIT; its license is in `vendor/fflate.LICENSE`.
