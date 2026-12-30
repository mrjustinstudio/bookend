# Third-party code and licenses

Bookend itself is GPL-3.0-or-later ([LICENSE](LICENSE)). It includes, or installs into its image,
the work of others under their own licenses, all compatible with the GPL.

## Copied into this repository

Kept unchanged in `frontend/public/foliate/` (one small change, described in its `NOTICE.md`), each
with its license file:

| What | Used for | License | License file |
| --- | --- | --- | --- |
| [foliate-js](https://github.com/johnfactotum/foliate-js), commit 78914aef4466 | The ebook reader | MIT | `foliate/LICENSE` |
| [pdf.js](https://github.com/mozilla/pdf.js) 5.5.207 | Reading PDFs | Apache-2.0 | `foliate/vendor/pdfjs/LICENSE` |
| pdf.js character maps (Adobe) | Text in PDFs written in East Asian scripts | BSD-3-Clause (Adobe) | `foliate/vendor/pdfjs/cmaps/LICENSE` |
| pdf.js standard fonts: Foxit | PDFs that use the standard fonts without embedding them | BSD-3-Clause (PDFium) | `foliate/vendor/pdfjs/standard_fonts/LICENSE_FOXIT` |
| pdf.js standard fonts: Liberation | The same | SIL Open Font License 1.1 | `foliate/vendor/pdfjs/standard_fonts/LICENSE_LIBERATION` |
| [zip.js](https://github.com/gildas-lormeau/zip.js) (minified) | Opening EPUB files (zip archives) | BSD-3-Clause | `foliate/vendor/zip.js.LICENSE` |
| [fflate](https://github.com/101arrowz/fflate) (minified) | Unpacking compressed data | MIT | `foliate/vendor/fflate.LICENSE` |

## Built into the website

The website's build (`frontend/package.json`, exact versions in `package-lock.json`) bundles React,
React DOM, React Router and their helpers (scheduler, cookie-es, @remix-run/route-pattern), all MIT,
and the icons from [Lucide](https://lucide.dev/) (`lucide-react` 1.96.0, ISC; only the icons Bookend
imports are bundled).
The tools that only build and test it (Vite, Tailwind CSS, Vitest, ESLint and their dependencies)
aren't part of what's shipped.

## Built into the phone and TV apps

The phone app (`mobile/package.json`, exact versions in `package-lock.json`) bundles React, React
Native, Expo and its modules (audio, file system, secure store, SQLite, status bar, assets), React
Navigation, react-native-screens, react-native-safe-area-context, react-native-webview and
react-native-web, all MIT. Its icons are [Lucide](https://lucide.dev/)'s (`lucide-react-native` 1.96.0,
ISC; each icon is imported from its own file, so only the icons the app uses are bundled), drawn by
[react-native-svg](https://github.com/software-mansion/react-native-svg) 15.16.0 (MIT). The TV app
(`tv/package.json`) uses React Native for TV and Expo's modules (including image, video and
keep-awake), all MIT, and has no icons. The tools that only build and test them (Jest, ESLint)
aren't part of what's shipped.

**Pinned versions (npm `overrides`).** Some packages ask for an older version of a helper that
has a known security problem, and no newer release of the package fixes that yet. The apps'
`package.json` files then ask npm for the fixed version instead. Each one can go once the package
named here asks for the fixed version itself (look again with every Dependabot update, and at the
latest on 2027-03-31):

| Fixed version | Instead of | Asked for by | Reaches the app? |
| --- | --- | --- | --- |
| parse5 8.1.1 or newer | 7.x | Jest's jsdom test setup | No: tests only (phone and TV) |
| glob 14.0.6 or newer | 9 to 13 | Jest's file finding and coverage | No: tests only (phone and TV) |
| minimatch 11.0.8 or newer | 7 to 10 | Jest, Expo's build fingerprint | No: build and test tools (phone and TV) |
| css-what 8.1.0 or newer | 6.x | react-native-svg's CSS styling (`react-native-svg/css`, through css-select 5) | No: Bookend and Lucide never load that part (phone) |
| domutils 4.1.2 or newer | 3.x | the same | No: the same (phone) |

## Installed into the Docker image

The server's Python packages (`backend/pyproject.toml`) and what they bring along:

| Package | License |
| --- | --- |
| FastAPI, Pydantic, pydantic-core, pydantic-settings, SQLAlchemy, anyio, h11, PyYAML, watchfiles, httptools, typing-inspection, annotated-types, annotated-doc | MIT |
| Starlette, uvicorn, httpx, httpcore, websockets, click, idna, python-dotenv | BSD-3-Clause |
| Pillow | MIT-CMU (HPND) |
| certifi | MPL-2.0 |
| typing_extensions | PSF-2.0 |

The image is built on the official `python:3.15-slim` image (Debian and Python, under their own
licenses); `node:26-alpine` is used only to build the website and isn't in the final image.

## Fetched while running

None of this is part of this repository or the image. It's looked up when needed, and what's kept
stays in your server's database:

- Book descriptions from [Open Library](https://openlibrary.org/), for books whose file has none.
- Covers, chapters and book details from Audible and [Audnexus](https://audnex.us/), through your
  own Audiobookshelf.
- Comic details (summaries, creators, issue numbers and covers) from your own Kavita, which reads
  them from the files themselves (their `ComicInfo.xml`). Tagging tools often fill those in from
  [Comic Vine](https://comicvine.gamespot.com/); Bookend never contacts Comic Vine itself.
- The lists behind automatic collections (Hardcover and Open Library lists, trending books) from
  your own Bindarr, if you connect one.
