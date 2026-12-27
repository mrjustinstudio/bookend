# Third-party code in this folder

Bookend's ebook reader uses these files as they are, with one change (below). The browser loads
them only when someone opens an ebook.

Changed by Bookend (Dec 13, 2026): `paginator.js`, swipes. A clear sideways swipe (30 px or more,
more sideways than up or down) turns exactly one page, however slowly the finger lifts; foliate
alone turns only when the finger is still moving fast at the very end. Marked "Bookend:" in the
file (`snap`, `#onTouchStart`, `#onTouchEnd`).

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
