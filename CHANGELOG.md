# Changelog

What changes in each version of Bookend's server and website. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/) (0.x while it's a beta).

## [Unreleased]

### In the phone, Apple TV and Android Auto apps (not public yet)

- The phone app opens on a real opening screen: the Bookend book alone, in blue, on Bookend's light
  or dark background as the phone is set. It goes as soon as the first screen is ready, and after
  3 seconds at the most, so a slow sign-in check or an unreachable server never leaves it up.
  Android Auto starts without it. (New package: expo-splash-screen.)

## [0.10.0-beta.2] - 2026-12-30

A small beta on top of 0.10.0-beta.1: one fix, newer packages, and the Android app's home-network
fix. The database doesn't change (it stays at version 7), the API is the same, and there's nothing
to do after updating. Every fix in 0.9.1 was already in 0.10.0-beta.1. The phone, Apple TV and
Android Auto apps aren't public yet; what's new in them is listed at the end, under its own heading.

### Fixed

- Saving the listening place while the same session was closing (leaving the page as a save went
  out, or two closes at once) no longer fails with a server error or logs a database warning. The
  player is told the session has ended and starts a new one when it plays on.

### Changed

- Package updates: the server needs FastAPI 0.169 or later, uvicorn 0.58 and pydantic-settings
  2.16.4 (a new image already installs these or newer). The website uses React Router 8.5.5, and
  its build Vite 8.4.6 and Vite's React plugin 6.4.0.
- The server needs websockets 17.4 or later (for Audiobookshelf's live connection, which finds new
  books as they're added). A new image already installs it. A test now drops that connection over
  a real WebSocket and checks Bookend connects again and hears the next new book.
- Security problems can be reported privately on GitHub too (Security > Report a vulnerability), as
  SECURITY.md now says, as well as by email.
- The README shows the 0.10 Home page (light or dark, as your GitHub is set) and covers the setup
  checklist, search as you type, the light look, Copy diagnostics and Your data.

### In the phone, Apple TV and Android Auto apps (not public yet)

- The Android app reaches a Bookend at a plain http:// address on the home network (such as
  http://192.168.1.10:7990) in the finished app too, not only in test builds. It still sends plain
  http only to a home address: a private IPv4 address, the phone itself or a `.local` name. That
  holds for every request, picture, download and track, the car's covers, and after a redirect.
- A name that only starts like a home address (`10.example.com`) no longer counts as one, so it
  needs https:// like any other.
- The first screen says why an http:// address was turned down, with an example of one that works,
  in all five languages.
- The iPhone and Apple TV apps say they may reach addresses on the home network
  (`NSAllowsLocalNetworking`), which iPhones with iOS 17 or later need for an IP address.
- Only Bookend's own pictures and files get this phone's Bookend key. Bookend sends only its own
  today, so this keeps it that way if another site's picture ever turns up.

## [0.10.0-beta.1] - 2026-12-30

The second public beta, for the Docker image. Upgrading from 0.9.0 brings the database up to date
by itself (to version 7), after a backup. The phone, Apple TV and Android Auto apps aren't public
yet; what's new in them is listed at the end, under its own heading.

### Security

The first fourteen are problems Bookend's own checks found in 0.9.0. Updating to 0.10.0-beta.1 fixes
them, with nothing to do afterwards. The rest are about how Bookend is built and checked.

- Age ratings hold by address too: a profile can't open the cover, picture, cover search, problem
  report, series, author page or comic collection of a title above its rating, or one hidden from
  it, by typing its address. A collection or reading order shows only the titles it may see.
- The Audiobookshelf admin, Kavita and Bindarr keys are kept with the address they were checked
  against. If the server's address setting changes, Bookend sends the key nowhere and asks an admin
  to enter it again (the Connections page says why). Keys saved before this are tied to the address
  Bookend has when it first starts after the update.
- The saved Navidrome password is only sent to the address and account it was typed for: changing
  either asks for it again.
- The ebook reader takes a book's own scripts and script links out as each page opens (on top of
  the page's rules), and a link to another site opens on its own, http and https only.
- No inline styles anywhere: pages may only use Bookend's own style files (the page rules no
  longer allow `unsafe-inline`). The ebook reader moves a book's own style blocks and style
  attributes out of its pages, and still shows them; the server's own pages (privacy, API docs,
  "Bookend can't start") allow only their own style, by its hash.
- Requests are limited to 1 MB (uploads keep their own limits: backups, covers, pictures), and a
  small picture that would open huge is turned away before it's read.
- A number too big for the database (2^63 or more, or a huge negative one) in an address or a request
  is turned down (422) on every route instead of failing, and the BookLore move-over leaves such
  numbers out.
- A Basic sign-in header from a proxy no longer skips the check for changes sent from another site.
- The BookLore address box refuses a cloud server's own settings address (169.254.169.254 and its
  other spellings); home addresses still work.
- Keys and one-time codes in addresses never reach the log, and Google Books problems are logged
  without the address.
- Every page and answer turns off browser features Bookend doesn't use (microphone, camera, location
  and others, by Permissions-Policy), and pages load only Bookend's own files, which other sites
  can't load (Cross-Origin-Embedder-Policy and Cross-Origin-Resource-Policy).
- The image no longer carries pip, nor the old part of setuptools pip brings (CVE-2025-47273).
- A key or address Bookend can't use gets words that say what's wrong, never a server error: a
  key with a space or letters outside plain ASCII (the Kavita and Audiobookshelf admin key checks
  crashed on these), an address in Navidrome's or BookLore's box that isn't http(s) with a host,
  and a `BOOKEND_ABS_URL`, `BOOKEND_KAVITA_URL` or `BOOKEND_BINDARR_URL` setting that isn't one.
- The mail address check (Send to Kindle's sender and addresses) can't be slowed down by a long,
  made-up address.
- Each release's image is signed by GitHub (check it with `gh attestation verify`) and comes with a
  parts list (SPDX SBOM) and its build record, attached to the image and on the release page.
- Image tags: a beta gets `:beta`; a stable gets `:latest`, `:X.Y` and `:X` too. Image tags have
  no "v" (`:1.0.0`), and an older fix never moves a tag a newer release holds.
- Every GitHub Actions step is pinned to an exact version. A new quality check
  (`.github/workflows/quality.yml`) runs secret scanning, Semgrep, Trivy, a check of who each route
  answers, Schemathesis, ZAP, Playwright with axe, and Lighthouse on each push, each release and
  weekly in the public repository, and when started by hand anywhere.
- CodeQL reads the server's and the website's code weekly, and their packages are checked against
  known problems weekly too (`.github/workflows/security.yml`), in the public repository.
- Package updates for clean audits: minimatch 11.0.31 (in the website's build tools), and
  SQLAlchemy 2.1.10 or newer for the server.

### Added

- A light look for the website: Settings > Appearance offers System (the default, which follows
  the browser's light or dark setting), Light and Dark, kept in each browser. A book's own page
  colours stay under Reading.
- Light and dark versions of the tab icon, the home-screen icon and the installed app's icons,
  which follow the browser's setting or the look in use.
- Backups for admins (under Admin in the menu): back up now, download, delete and restore backups (or restore an
  uploaded one, after a fresh backup is made). A daily backup keeps the newest 7. A backup is
  Bookend's database and settings, never the books, and holds your keys, so keep it private.
- A note for admins when a newer Bookend is out (asked of GitHub once a day, never offering test
  versions), with a count by System and the release notes on System > Updates. It can be turned
  off.
- Safe upgrades: the database has a version number, and each newer Bookend brings older databases
  up to date in numbered steps. A database from a newer Bookend is refused instead of guessed at.
- Live API docs on every server: `/docs` (a readable page) and `/openapi.json`, the routes other
  apps may use.
- System > Status shows admins the database's version and size, the last backup, what the server
  runs on, its data and log folders and the disk space left. Everyone's version is on My account >
  About.
- Bookmarks with notes. In audiobooks (the player) they're Audiobookshelf's own, so they sync
  with its apps; in ebooks (the reader) Bookend keeps them. The privacy policy says where each is kept.
- Bookend can live under a path behind a reverse proxy (`https://example.com/bookend`): set
  `BOOKEND_URL_BASE=/bookend`. The website's pages, files, reader and links follow it. Without it
  nothing changes.
- Comics show two pages side by side when the screen is wide (Settings or the reader's gear:
  Pages at a time, Auto, One or Two). The cover and wide pages show alone; manga reads right to
  left across the pair.
- Zoom in comics: pinch, double-tap the middle, Ctrl + mouse wheel, or + and - keys. Drag to move
  about; Zoom out, a double tap or turning the page goes back.
- The demo server draws comic pages, so the comic reader can be tried there, and connects a
  made-up Audiobookshelf admin key, so Users and Matching can be too.
- Music from Navidrome: albums, artists and playlists. An admin connects Navidrome under
  Connections.
- Podcasts from Audiobookshelf's podcast libraries: shows, the newest episodes and each episode's
  place.
- What each person sees: admins choose, per profile, audiobooks, ebooks, comics, music and
  podcasts.
- Age ratings: a highest rating per person, and the Ratings page for admins. Books above it don't
  show, and a page that can't open says why. Kids profiles carry a Kids label.
- Manga: page order per series (right to left by default), and manga found from Kavita's tags as
  well as its manga libraries.
- Magazines: issues by date, newest first, and a Magazines shelf on Home.
- A setup checklist after the first sign-in, connecting each app one at a time, with a "Setup not
  finished" reminder until it's done.
- System > Updates: each release's notes inside Bookend.
- Search runs as you type (after two letters and a short pause).
- Pages say why they can't show: loading shapes, "not allowed" and age-rating messages, and a Try
  again button when something didn't answer.
- Bookend comes in English, Spanish, French, German and Portuguese (Brazil): the website and the
  server's messages. It follows the browser's language until the person picks one.
  TRANSLATING.md says how to help.
- The account menu (the round badge at the top right) holds My account, Your devices, Link a TV,
  the theme (System, Light or Dark), Language, Keyboard shortcuts and Sign out, and works by keyboard. For
  admins it has Restart, which says how many people are playing something, waits for what's being
  saved, starts Bookend again by itself whatever the container's restart setting, and reloads the
  page when it's back (plus Shut down where Bookend doesn't run in a container). Who restarted it
  is in Logs.
- Keyboard shortcuts: `/` or Ctrl/⌘ K for Search, `?` for the list of every key, Esc to close.
- Move over from BookLore or Grimmory, on My account: each person signs in to BookLore with their
  own user name and password (used once, never kept) and sees what would come across before
  anything is saved: their shelves (as their own collections), finished books, reading places
  (ebooks, PDFs, comics and audiobooks) and bookmarks. Books are found by ISBN, ASIN, file or
  title and author; the ones Bookend isn't sure of are theirs to pick. Bookend backs up its
  database first, never changes anything in BookLore, keeps a newer place it already has, brings
  only what's new when run again, and can undo it. What didn't come across, and why, can be saved
  as CSV or JSON. An admin turns it on by giving BookLore's address on Users. (Database version 6.)
  Comics in Kavita come across too: their places land on the comic issue in Kavita, found by
  file or by series and issue number, and only for comics that person may see. If Kavita doesn't
  answer, the move-over says so and brings the rest.
- Copy diagnostics, on System > Status: a plain-text report for a bug report (version, schema,
  sizes, counts, each connection's check and the last 20 warnings and errors), with people's names,
  Kindle and mail addresses, connection addresses and keys, and file paths left out. If the browser
  won't copy (a plain http:// address), the text is shown selected to copy by hand. Admins only.
  A very long log line is cut to 2,000 letters before it's checked, so it can't hold up the server.
- Your data, on My account: download everything Bookend keeps about you (account, settings,
  places, bookmarks, collections, signed-in devices, reported problems, move-overs, and your own
  progress and audiobook bookmarks from Audiobookshelf) as JSON, or as CSV files in a zip
  (`GET /api/me/export`, `GET /api/me/export.zip`). Never a password or sign-in key. The privacy
  policy says so, and now also covers the move-over and the language you pick.
- A language for each person, saved with their account, so every browser they sign in on speaks
  it: Language in the website's account menu. Until someone picks one, the browser's language is
  used, as before; an upgrade picks nobody's. Other apps can set it with
  `PUT /api/me/language`. (Database version 7.)

### Changed

- An admin section in the menu holds Users, Connections, Backups, Matching, Chapters, Problems,
  Ratings, Logs and System. Settings keeps each person's own choices (Player, Reading,
  Appearance). Old addresses still open the right page.
- Before every database upgrade Bookend makes a backup first. A database from a newer Bookend gets
  a page that explains it, instead of only a log line. The database is now version 7; older ones
  are brought up to date by themselves.
- Bookend asks "are you sure?" in its own dialog, never the browser's pop-up.
- The admins' Reports page is now called Problems, as in Bookend's other apps (`/reports` still
  opens it). "Report a problem" on a book's page stays as it is.
- Icons are Lucide's, in place of the hand-drawn ones.
- One tab style (pills) on Library, Comics and Music, and a book's buttons in one row with a "…"
  menu for the rest.
- Light mode is a grey page with white cards.
- On stopping (`docker stop` or Restart), requests under way get up to 8 seconds to finish, so a
  long audio stream can't hold it up.
- The health check (`/api/system/health`) fails with status 503 when Bookend can't use its own
  database, so Docker marks the container unhealthy; it also gives the version. Audiobookshelf or
  another server being off doesn't count: restarting Bookend wouldn't fix it, and a new install
  isn't unhealthy before it's set up.
  System > Status shows admins whether the database and every connection work: Audiobookshelf,
  Kavita, Bindarr and Navidrome (checked as the page opens), Google Books (its last check) and mail
  (set up or not).
- The website honours "reduce motion": placeholders stop pulsing and nothing slides or fades.
- Dark: box and quiet-button outlines and the faintest notes are a little brighter, so they meet
  WCAG AA; the count badges and the Delete buttons have darker words or a darker red.
- Each website page's title is its main heading (for screen readers), and the browser tab says
  which page it is ("Collections · Bookend", a book's name on its page).
- Big libraries are quicker: with 50,000 books a child's profile with an age rating gets its lists
  in about 0.3 s instead of 1.3 s or more, and the All tab and lists of a genre, narrator or year do
  less work for every page.
- The website loads each page's code when it's first opened, so the first visit downloads less (the
  main script went from 674 KB to 387 KB, 121 KB compressed). A tab left open across an update
  reloads once to get the new pages, and says so if a page still can't load.
- Every page has one main area and one main heading, with headings going down one level at a time,
  the sign-in page included. The readers and the player name the book for screen readers and in
  the tab's title.
- Links inside sentences are underlined, not only coloured (on My account, Connections, Set up
  Bookend and Send to Kindle).

### Fixed

- A book's, author's or series' description shows written-out characters as written:
  `&amp;lt;` shows as `&lt;`, no longer as `<`.
- A server running a beta (like this one) is told when its full release is out, on System >
  Updates. Betas themselves are still never offered.
- Spanish, French and Portuguese: the move-over summary counts finished books properly
  ("1 marcado como concluído", not "1 marcados").
- The Music page has its main heading (and its tab says "Music · Bookend"), and an album with one
  song says "1 song", not "1 songs".
- Book, comic, collection, album and podcast cards, and an album's songs, are named by the words
  they show (title first, then author), so someone using voice control can say what they see.
  The browser tab of an album or show with the Explicit mark no longer ends in "E".

### In the phone, Apple TV and Android Auto apps (not public yet)

These apps are still in testing and aren't published, so nothing above needs them. When they come
out, they'll have:

- Music from Navidrome and podcasts, on the phone, the Apple TV and Android Auto.
- Bookmarks with notes in the phone's player and reader, zoom in the phone's comic reader, and
  search as you type.
- The five languages. The language saved on the account (More > Language on the phone) is used
  on the Apple TV and in the car too, and the few car buttons Android draws itself follow the
  phone.
- A server address with a path, for a Bookend under `BOOKEND_URL_BASE`.
- For admins, the More menu lists every admin page, and "Open on the website" for what the app
  can't do.
- Lucide's icons, light mode, and main buttons in the website's colours.
- They ask for nothing but the iPhone's home-network question (only when the server is on your home
  network), in the phone's language. There's no Face ID text, and the Android app lists no
  microphone, camera, storage, fingerprint or "display over other apps" right.
- Settings leaves out "Next and previous on headphones": the apps' audio player can't change
  chapter from the lock screen or car, so it says so instead.
- Package updates for clean audits: node-forge 1.6.0, minimatch 11.0.31, css-what 8.1.0 and
  domutils 4.1.2.

## [0.9.1] - 2026-12-30

**Who is affected:** anyone running 0.9.0. Anyone who could reach Bookend, signed in or not, could
send it a request big enough to use up the server's memory and stop it. 0.9.1 turns such requests
away, along with three smaller problems below. 0.10.0-beta.1 already has these fixes.

**What to do:** update to 0.9.1. Nothing changes in the database, and there's nothing to do
afterwards.

### Security

- Requests are limited to 1 MB; the two uploads (a cover, a picture) keep their 10 MB. Before this,
  a request of any size was read whole, even before signing in.
- A small picture that would open huge (a PNG, WebP or GIF over 16 million pixels) is turned away
  before it's read; a JPEG is read at a smaller size, and two pictures are read at a time at most.
- A Basic sign-in header from a proxy in front of Bookend no longer skips the check for changes
  sent from another site. Only the phone apps' own key does.
- The image no longer carries pip, nor the old part of setuptools pip brings (CVE-2025-47273).

## [0.9.0] - 2026-12-27

The first public release, a beta.

Before this, Bookend was built and used privately from December 2026 on one home server. Those
versions (0.1.0) were never published; this one carries everything they had, ready for other
people's servers.

### What's in it

- Sign-in with Audiobookshelf accounts; Audiobookshelf admins are Bookend admins. Each device
  checks with Audiobookshelf every 10 minutes, so changes there reach Bookend.
- Home shelves, a Library with one card per book across libraries (the All tab), search, and
  book, series, author and details pages.
- A web player: speed, sleep timer, chapters, rewind and skip, double-tap skip, headphone keys, a
  pop-out player, and the listening place kept across devices.
- An ebook reader for EPUB, MOBI, AZW3 and PDF (foliate-js), with themes, fonts, warmth, dim and
  full screen; comics from Kavita, with a reader that goes right to left for manga.
- Collections: your own, Audiobookshelf's shared ones, Kavita's, and automatic ones from a rule
  (a series, an author, genres, tags, a Bindarr list or conditions).
- Your own covers, a shared picture gallery, cover sets for series and collections.
- Report a problem, a Reports page and Fix this book for admins.
- Automatic matching with Audible through Audiobookshelf when a book is added, with a Matching
  page to check and undo; chapters from Audible for books with none; descriptions from Open
  Library for books whose file has none.
- Send to Kindle (EPUB and PDF up to 50 MB) through a mail account an admin sets up.
- Link a TV with a code, and Your devices to sign any device out.
- Admin pages: Users, Connections, Logs, Matching, Chapters, Reports.

### New for the public release

- A new Bookend lets only an Audiobookshelf admin sign in first; everyone else can sign in after
  that. Servers someone has already signed in to don't change.
- The Docker image runs as `PUID:PGID` (default 1000:1000) instead of root, and hands an existing
  data folder to that user on its first start. `PUID=0` keeps running as root.
- Images for amd64 and arm64 at `ghcr.io/mrjustinstudio/bookend`, built by a release workflow.
- `docker-compose.yml` uses the published image and reads every setting from `.env`; it no longer
  trusts a whole Docker network for forwarded headers (set `BOOKEND_TRUSTED_PROXIES` to your
  proxy's address).
- Kavita's default address uses Kavita's own port, 5000.
- The website stops waiting after a minute (longer for uploads and Send to Kindle) and says so,
  instead of loading forever when the connection drops.
- The server side of the coming Apple TV app's fireplace films takes any plain name, so new
  films need no server change.
- The version shown in the app comes from the package, never a second copy.

[Unreleased]: https://github.com/mrjustinstudio/bookend/compare/v0.10.0-beta.2...HEAD
[0.10.0-beta.2]: https://github.com/mrjustinstudio/bookend/releases/tag/v0.10.0-beta.2
[0.10.0-beta.1]: https://github.com/mrjustinstudio/bookend/releases/tag/v0.10.0-beta.1
[0.9.1]: https://github.com/mrjustinstudio/bookend/releases/tag/v0.9.1
[0.9.0]: https://github.com/mrjustinstudio/bookend/releases/tag/v0.9.0
