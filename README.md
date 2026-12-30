# Bookend

Listen to audiobooks and read ebooks and comics from your own server, in your browser. Bookend
plays and shows what's in your [Audiobookshelf](https://www.audiobookshelf.org/) (audiobooks and
ebooks) and [Kavita](https://www.kavitareader.com/) (comics), and everyone signs in with their
Audiobookshelf account. Phone apps (iPhone and Android) and an Apple TV app are in testing; they
join this repository when they're released.

**Status: beta (0.10).** It runs every day on its first home server, but it's new to everyone
else's. Please [open an issue](https://github.com/mrjustinstudio/bookend/issues) when something
doesn't work.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/home-light.png">
  <img src="docs/images/home.png" alt="Bookend's Home page with a made-up library: Continue Listening, Recently Added and Continue Reading shelves of audiobook and ebook covers, with Podcasts, Comics and Music in the menu">
</picture>

- **Listen**: speed, sleep timer, chapters, rewind 10 s and skip 30 s (double-tap too), headphone
  and keyboard keys, a pop-out player, and your place kept across devices. Every amount is yours to
  change in Settings.
- **Read**: EPUB, MOBI, AZW3 and PDF in the browser, with themes (including E-Ink and Night), fonts,
  warmth and dim, and full screen. Comics from Kavita, manga right to left, two pages side by side on a wide
  screen (the cover and wide pages alone), and zoom: pinch, double-tap the middle, or Ctrl + wheel.
- **One card per book** across libraries, with every copy (audiobook, ebook, comic) on its page.
- **Collections**: your own, shared ones, Kavita's, and automatic ones kept up to date by a rule.
- **Your own covers**, a shared gallery of pictures, and **Report a problem** for anyone.
- **Automatic matching** and chapters from Audible through Audiobookshelf, and descriptions from
  Open Library for books that have none.
- **Send to Kindle**, **Link a TV** with a code, and the whole website in the phone's browser.
- **Search as you type**, **keyboard shortcuts** (`/` or Ctrl/⌘ K for Search, `?` lists them all),
  and for admins a **Restart** in the account menu that reloads the page when Bookend is back.
- **Light or dark**: Settings > Appearance follows the browser's setting, or keeps to Light or
  Dark. With "reduce motion" on, nothing pulses, slides or fades.
- **Move over from BookLore or Grimmory**: everyone's shelves, finished books, places and
  bookmarks (comics in Kavita too), shown first, backed up, and undoable.
- **Music and podcasts**: albums, artists and playlists from your own
  [Navidrome](https://www.navidrome.org/), and podcasts from Audiobookshelf, with the newest
  episodes first. Manga and magazines get their own page order and shelf.
- **Each profile its own**: admins choose what each person sees (audiobooks, ebooks, comics, music,
  podcasts) and a highest age rating, held on every page and address.
- **Five languages** (English, Deutsch, Español, Français, Português (Brasil)), picked once per
  account under Language in the account menu, or each browser's own. The phone, Apple TV and car
  apps will have them too.

## Install with Docker

You need Docker with Compose, and Audiobookshelf 2.26 or newer that Bookend can reach. Kavita (for
comics) and Bindarr (lists for automatic collections) are optional.

1. Make a folder for Bookend and put two files from this repository in it:
   [`docker-compose.yml`](docker-compose.yml), and [`.env.example`](.env.example) renamed to `.env`.
2. In `.env`, set `BOOKEND_ABS_URL` to your Audiobookshelf address as Bookend reaches it, plus
   Kavita's and Bindarr's if you use them, and your time zone.
3. Start it, in that folder:

   ```sh
   docker compose up -d
   ```

4. Open `http://<your-server>:7990` and sign in with an Audiobookshelf **admin** account. On a new
   Bookend an admin signs in first; everyone else can sign in after that, with their own
   Audiobookshelf user name and password.
5. **Set up Bookend** opens next: a checklist that connects each app one at a time, with a "Setup
   not finished" reminder until it's done. The keys it asks for are in the next section; the same
   list stays on **Connections**.

The image is `ghcr.io/mrjustinstudio/bookend` for amd64 and arm64. `:latest` is the stable version;
use `:beta` to try the next one early, or a version such as `:1.0.0` (no "v"), `:1.0` or `:1` to stay
on it. Each release's image is signed, and comes with a parts list (an SPDX SBOM) on its GitHub
release page; check an image with
`gh attestation verify oci://ghcr.io/mrjustinstudio/bookend:<version> --owner mrjustinstudio`.
To update: `docker compose pull`, then `docker compose up -d`. To build it from this
repository instead, swap the `image:` line in `docker-compose.yml` for `build: .` and run
`docker compose up -d --build`.

### Connections

After the first sign-in, an admin opens **Connections** and pastes:
- an Audiobookshelf API key made for an admin user (Audiobookshelf: Settings, API Keys, Add API Key,
  then that user under "Act on behalf of user"), for the Users page, Delete my account, automatic
  matching and Fix this book (that user needs Can Update and Can Delete ticked);
- a Kavita auth key (Kavita: the gear at the top right, then Auth Keys / OPDS under Account), for comics;
- the Bindarr API key (Bindarr: Settings, Security, API key, Copy), for automatic collections that use
  Bindarr's lists.

## Configuration

Settings come from `.env` (or the container's environment).

| Setting | Default | What it does |
| --- | --- | --- |
| `BOOKEND_ABS_URL` | `http://127.0.0.1:13378` | Audiobookshelf, as Bookend reaches it |
| `BOOKEND_KAVITA_URL` | `http://127.0.0.1:5000` | Kavita, for comics (optional) |
| `BOOKEND_BINDARR_URL` | (none) | Bindarr, whose lists can feed automatic collections (optional) |
| `BOOKEND_TRUSTED_PROXIES` | `127.0.0.1` | Reverse proxies whose forwarded headers are believed: just the proxy's own address (below) |
| `BOOKEND_URL_BASE` | (none) | A path to serve Bookend under, like `/bookend`, behind a reverse proxy (below) |
| `BOOKEND_SESSION_IDLE_DAYS` | `30` | A device unused this long is signed out |
| `BOOKEND_LOG_LEVEL` | `INFO` | Log detail |
| `BOOKEND_PORT` | `7990` | Port to listen on |
| `BOOKEND_DATA_DIR` | `/data` in Docker | Database, logs and pictures |
| `PUID` / `PGID` | `1000` / `1000` | The user and group Bookend runs as, and that own the data folder |
| `UMASK` | `022` | Permissions of new files |
| `TZ` | `UTC` | Time zone, for the times in the logs |

### The data folder

`./data` next to `docker-compose.yml` (`/data` inside the container) holds the database, the logs,
the pictures people upload, and each signed-in device's Audiobookshelf keys and the keys pasted on
Connections, and Bookend's own backups (`backups/`). Back it up, and keep it private.

### Backups and restoring

Admins have **Settings > Backups** on the website:

- **Back up now**, and a list of backups with their date, size and the Bookend version that made
  them. Each can be downloaded, restored or deleted.
- **Daily backup** (on to start with): one a day, keeping the newest 7 (up to 30). Backups made by
  hand, and the one made before each restore, stay until someone deletes them.
- **Restore** a listed backup, or one uploaded from your computer. Bookend checks the file first,
  always makes a fresh backup of how things are, then puts the backup in place and brings it up to
  date for this version. A backup from a newer Bookend is turned down.

A backup is a zip holding Bookend's database (every account's settings and sign-ins, collections,
reports, comic places, matching history, Bookend's settings and the keys pasted on Connections) and
a small description. It never holds books, audio, comics, listening progress (that's
Audiobookshelf's) or the pictures people upload (back up `pictures/` in the data folder for those).
**A backup contains your keys: keep it private.**

### Updates

Your database is safe across updates: each one has a version number, and a newer Bookend brings
an older database up to date step by step when it starts (an older Bookend won't open a newer
database). Back up before a big update anyway.

Once a day Bookend asks GitHub for its newest release (only that address, with no sign-in and
nothing about your server). When a newer full release is out, admins see a small note at the top
of the website and a count on **System**, and **System > Updates** shows every version's notes;
test versions (a version with a hyphen, like `1.0.0-beta.1`) are never offered. Turn the check
off under **Backups > New versions**. Offline servers just don't hear.

Bookend runs as `PUID:PGID`, not root, the way the *arr images do. On start it hands the data
folder to that user if anything in it belongs to someone else (a folder made by an older image that
ran as root, say), then switches to it. `PUID=0` keeps running as root. On a Synology, `id` in an
SSH session shows your own user and group numbers.

### Behind a reverse proxy

For HTTPS from outside your home, put a reverse proxy in front of port 7990 and set
`BOOKEND_TRUSTED_PROXIES` to the proxy's own address, so Bookend sees each visitor's real address
(for the wrong-password limit) and marks its cookie Secure. List only the proxy: any address listed
may claim to be anyone. A proxy that reaches Bookend through Docker's network shows up as that
network's gateway, often `172.17.0.1`; `docker network inspect bridge` shows it.

### Under a path

To share one address with other apps (`https://example.com/bookend` instead of a name of its own),
set `BOOKEND_URL_BASE=/bookend` and send that path to Bookend. The proxy may pass the path on or
take it off; Bookend answers either way, and still answers on port 7990 without it (the
container's health check uses that). The base may hold letters, digits and `- . _ ~`, and can't
start with `/api`. For example, with nginx:

```nginx
location /bookend/ {
    proxy_pass http://127.0.0.1:7990;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

Or with Caddy: `handle /bookend* { reverse_proxy 127.0.0.1:7990 }`.

In the phone and TV apps, type the whole address, path included:
`https://example.com/bookend`. Without `BOOKEND_URL_BASE` (the default) Bookend lives at the
root of its address, as before.

## What it does

### Automatic matching

With the admin key in, Bookend listens to Audiobookshelf's live connection. When Audiobookshelf
adds an audiobook (its folder watcher or a library scan), Bookend looks for it on Audible through
Audiobookshelf, scores what comes back out of 100 (title, author, narrator and length), and above
85 fills in only the fields that are empty, plus a cover if there's none. Then it adds Audible's
chapters to a book with one chapter or none, if the lengths are within 1%. There are no timers:
the only other times it looks are when Bookend starts and after the connection comes back, for
books added while it was away. The first time, it looks through the whole library once.

Titles and names taken from file names still match: "A.C. Clarke - Dolphin Island - 001" is
Audible's "Dolphin Island" by Arthur C. Clarke. Initials stand for the names they start, a
missing middle name costs little, and a track number or the author's name in front of a title
is left out. When Audible's search finds nothing good, Bookend asks again with the cleaned title,
then with only the author's family name.

Anything it isn't sure about waits on the **Matching** page (admins) with Audible's closest
results; every change is listed there and can be undone. Each switch can be turned off there,
and each book page has **Match now** for admins.

### Descriptions for books whose file has none

When a book's description is missing, or is only a note about the file ("Uploaded by ..."),
its page shows one from Open Library (asked directly: free, no key; only the ISBN or title is
sent), or else from Audible through Audiobookshelf's own book search (title only), marked
"Description from Open Library" or "from Audible". Only a result with the same title and author
is used. It's looked up the first time the page opens (at most about 8 seconds) and kept in
Bookend's database. Nothing is written to Audiobookshelf, so a description added there later is
shown instead. A book with nothing found is looked up again after a week, or when it's renamed;
one whose lookup failed, after an hour. (Google Books isn't used: without an API key it turns
most requests away with "quota exceeded".)

### The book page

Under the title and buttons, on the website and in the phone app alike: the description (a long
one shows its first lines and **More**); **Details**, listing only what Audiobookshelf knows
(series, narrators, published date, publisher, language, genres, tags, ISBN, length, size, the
ebook's format and size, the day it was added); the audiobook's chapters with the one you're
listening to marked "You're here"; and rows of **More in** each series (in order) and **More by**
each author, from the same library (`GET /api/items/{id}/related`; a book shows in one row only,
and empty rows are left out). Names stored family name first with several people in one
("Marrs, Jim; Dolan, Richard M.") read "Jim Marrs and Richard M. Dolan" in the row's label.

### One card per book (the Library's All tab)

The Library opens on **All**: every library you can see at once, one card per book, with small
icons for the kinds the library has it as (audiobook, ebook, comic, magazine). The tabs after it
still show one library each. Copies are one book when their title and author match (an ISBN in
brackets, "(… collection)" and ": A Novel" are ignored, and "Cline, Ernest" is "Ernest Cline") or
when they share an ISBN. Kavita's comics and magazines (a Kavita library with "magazine" in its
name) are in All for people who see comics; one joins a book only when its title, two words or
more, matches exactly one book. Titles and names show cleaned up; Audiobookshelf isn't changed.

A book's page lists its copies when there's more than one ("Ebook (EPUB) · eBooks · English").
Picking one opens it and is remembered for that person (`version_choices` table), and so is the
copy they press Play or Read on; the All card opens their pick. Reading places stay per copy, as
Audiobookshelf keeps them. The lists are read whole (`limit=0`) and kept for two minutes
(`GET /api/all`, `GET /api/items/{id}/versions`, `PUT /api/items/{id}/version`).

Books Audiobookshelf flags missing or invalid (their folder was moved or set aside; it keeps them
until an admin runs "Remove items with issues") are left out of every list, shelf and search, and
of the Library's count. Covers show whole (letterboxed in the square), not cropped.

### Report a problem, and Fix this book (admins)

Anyone can press **Report a problem** on a book's page (Missing cover, Wrong cover, Wrong details
or Something else, plus a note). The phone app opens the same form (`/report/{id}`). The person
sees where their reports stand: "Reported", then "Fixed" or "Closed by an admin". Reporting the
same thing again while it's open adds the note to the one report; 50 open reports per person at
most (`reports` table, `POST /api/items/{id}/reports`).

Admins get a **Problems** page with the open count beside it in the menu. Each report links to the
book; **Fix** opens the book with **Fix this book** open; **Mark fixed** and **Done, no change**
close it (`GET /api/admin/reports`, `PATCH /api/admin/reports/{id}`).

**Fix this book** (admins, on a book's page; the phone app opens it in its web view) changes the
book in Audiobookshelf, so every app sees the fix:

1. **Cover**: search Audiobookshelf's cover sources (Best, Everywhere, Open Library, Audible,
   Apple Books, Google Books) and press a picture; or upload one (JPEG, PNG, WebP or GIF, up to
   10 MB); or paste a picture's web address. Found pictures are shown through Bookend
   (`/api/covers/found/{token}`): only addresses a search returned, only public websites, at most
   10 MB, and only real pictures.
2. **Details**: title, subtitle, authors, narrators, series and number ("Rama #2"), description,
   publisher, year, ISBN, language, genres and tags (`PATCH /api/items/{id}/details`).

Admins need Audiobookshelf's "Can update" and "Can upload" for covers.

### Collections

The Library (and Comics) has a **Collections** tab; the phone app has a Collections chip.

1. **Yours**: anyone can make their own collections, like playlists: books and comics, in their
   own order. Only they see them (`personal_collections` tables). Make one on the Collections
   page or from a book's **Add to a collection**; rename, reorder, take books out or delete it
   from its page (**Change**).
2. **Shared**: Audiobookshelf's collections. Admins make and change them in Bookend (Add to a
   collection, then a new shared collection). Audiobookshelf keeps a collection in one library,
   so Bookend keeps one per library with the same name and shows them as one, one card per
   book; adding a book adds its other copies too (its ebook goes in the eBooks library's part).
3. **Comics**: Kavita's collections, as the Kavita key's user sees them.
4. **Automatic** (admins, Collections, Automatic collections): a rule, and Bookend keeps an
   Audiobookshelf collection in each library up to date with it. Rules: a series (in series
   order), an author, genres or tags (any or all), a Bindarr list (the books the library has,
   in the list's order; needs the Bindarr key on Connections and `BOOKEND_BINDARR_URL`), or
   conditions (title, author, narrator, genre, tag, publisher, language, year, length, added in
   the last N days, has an audiobook or ebook; all or any; an order and a limit). **See which
   books** shows what a rule picks before it's saved. They update when Audiobookshelf adds
   books (Bookend hears it while automatic matching listens, and looks every 10 minutes for a
   newer book), and every day; **Update now** runs them at once. They use the Audiobookshelf
   admin key. A rule named like an existing shared collection takes that one over; deleting a
   rule deletes its collections unless "keep" is ticked.

### Bookmarks

1. **Audiobooks** (the player on the website, and Bookmarks on the phone's player): bookmark the
   time playing, with a note (it starts as the chapter's name). Tap a bookmark to go there; edit
   its note or remove it. These are Audiobookshelf's own bookmarks, so ones made in its apps show
   in Bookend and the other way round.
2. **Ebooks** (the bookmark button in the reader's top bar, on the website and in the phone
   apps): bookmark the page, with a note if you like, and go back to it later. A bookmarked page
   shows a filled bookmark. Audiobookshelf keeps only times for bookmarks, so Bookend keeps these
   itself (they're in its backups).

### Your own covers

1. **Choose my cover** (a book's page, a comic's page; the phone opens it in its web view): a
   picture from the book's gallery, an upload (JPEG, PNG, WebP or GIF, up to 10 MB), or for a
   book one the cover search finds. Only you see it, everywhere the book shows (the server swaps
   the cover in its answers to you; `main.PersonalCovers`). **Use the usual cover** goes back.
2. **The gallery**: every picture anyone puts up for a book or comic, for everyone to use.
   Whose a picture is isn't shown; its uploader or an admin can take it down (it goes for
   everyone who chose it).
3. **Collections**: **Choose a picture** on a shared or your own collection. Admins can choose a
   shared collection's picture for everyone; anyone's own choice wins for them.
4. **Use a cover set** (a series' page, a collection's page): pick several pictures at once;
   sorted by file name (1, 2, 10), they go on the books in order. Only you see them.
5. Pictures are checked, turned upright, stripped of what they say about themselves (camera,
   place), shrunk to 2,000 pixels and kept as WebP in the data folder's `pictures` (back it up
   with the database). At most 300 a day per person. Admins still change a book's cover for
   everyone with **Fix this book** (saved in Audiobookshelf).

### Details you can open

A book page's narrators, series, authors, publisher, genres, tags, language and year open a
list of every book in the library that shares them (one card per book; `GET /api/browse`).

### Fast away from home

- Lists of books, the web app's code and pages are sent squeezed (gzip); books, comics,
  pictures and audio, which are packed already, are not.
- The library's lists carry a fingerprint (ETag) and may be kept on the device ("private,
  no-cache"): an unchanged list comes back as "Not modified" with no body. Sign-in,
  accounts, devices, admin pages and logs are never stored ("no-store").
- A book's cover address carries its version (`?v=`), so covers are kept for good and a new
  cover comes with a new address. The web app's built code (`assets/`) is kept for a year;
  the page itself is checked every time, icons and the reader's modules after an hour.

## Security

- A new Bookend lets only an Audiobookshelf admin (or root) sign in first, so whoever runs the
  server sets it up before anyone else uses it. Bookend has no passwords of its own.
- Audiobookshelf decides who may sign in. Each device checks with it every 10 minutes (admin
  pages every minute), so someone turned off, removed or no longer an admin there loses that in
  Bookend too.
- Wrong passwords: 5 per address and 10 per user name in 15 minutes, then a 15-minute wait.
  There's no limit for everyone at once, so strangers can't close signing in for everybody.
- Bookend's pages only run Bookend's own scripts and use only its own styles, none inline (a
  Content-Security-Policy), and the reader also takes a book's scripts out of each page as it
  opens, so a script inside an ebook never runs. A book's own styles still show: the reader moves
  them out of the page (`frontend/public/foliate/restyle.js`). A link in a book to another site
  opens in its own tab. API answers can't run anything if opened on their own, and the audio routes
  pass on only sound.
- A saved key only goes to the address it was saved for: if `BOOKEND_ABS_URL`,
  `BOOKEND_KAVITA_URL` or `BOOKEND_BINDARR_URL` changes, the key is sent nowhere until an admin
  enters it again.
- Age ratings and the kinds someone may see are checked on every route that gives out a title, its
  file, cover or pictures, so typing an address doesn't get past them.
- Requests are limited to 1 MB (backups, covers and pictures have their own limits), and a picture
  that would open to a huge size is refused before it's read. Numbers too big for the database are
  turned down.
- Pages can't use the microphone, camera or location (a Permissions-Policy), load only Bookend's own
  files, and other sites can't load Bookend's covers, files or audio.
- Changes sent from another site's page with someone's cookie are turned down, including other
  sites under the same parent domain (a shared dynamic-DNS domain, say).
- The phone app opens Bookend's web pages with a one-time pass, so the page never sees the
  phone's key.
- A TV signs in with a code instead of a password: someone types the code it shows with their
  own password under **Link a TV** (`/link-tv`), which signs the TV in to Audiobookshelf with
  keys of its own. Codes last 10 minutes and work once; wrong codes count toward the
  wrong-password limit. **Your devices** (My account) signs any browser, phone or TV out.
- The container runs as an ordinary user (`PUID:PGID`), not root.
- API keys and passwords pasted into Bookend are never sent back to any page, and never written to
  the logs.
- **Your data** (My account) downloads everything Bookend keeps about you, as JSON or as CSV files
  in a zip: account, settings, places, bookmarks, collections, signed-in devices and reported
  problems. Never a password or sign-in key.
- Known limits: "Can download" hides saving to the phone, but streaming has to send the audio
  files, so someone determined can still save them. Comic pictures don't check which Kavita
  library they're in (the JSON does). The data folder holds keys in plain text, so keep it
  private.

To report a security problem privately, see [SECURITY.md](SECURITY.md).

## Help

- Questions, problems and ideas: [GitHub issues](https://github.com/mrjustinstudio/bookend/issues).
  Please say which version you run (it's on **My account**) and what you saw. Admins can add the
  text from **Copy diagnostics** on **System > Status**: the version, sizes, each connection's
  check and the last warnings and errors, with people's names, mail addresses, connection
  addresses, keys and file paths left out.
- Guides (install, connecting apps, accounts, matching, away from home):
  [wiki.mrjustin.studio/bookend](https://wiki.mrjustin.studio/bookend). Bookend's website:
  [readbookend.app](https://readbookend.app).
- Is it working? `http://<your-server>:7990/api/system/health` answers `{"ok":true,"version":"…"}`,
  or status 503 with `"ok":false` while Bookend can't use its own database (Docker then marks the
  container unhealthy). Audiobookshelf or another server being off doesn't make Bookend unhealthy,
  since restarting Bookend wouldn't fix it; System > Status shows it. The open health check says
  only that and the version.
  Admins see every check, Kavita and Bindarr included, with the database's version and size,
  the last backup, the data folder and the disk space, on **System > Status**, and have a **Logs**
  page; `docker logs bookend` shows the same. Everyone finds the version on **My account**,
  under **About**.
- Forgot a password? It's the Audiobookshelf password, so an admin sets a new one on Bookend's
  **Users** page (or in Audiobookshelf).

## Develop

Needs Python 3.11 or newer (the image uses 3.15) and Node 22.22 or newer (the image and CI use
Node 26, the current LTS).

```sh
cd backend && pip install -e '.[dev]' && pytest
cd frontend && npm ci && npm test && npm run dev
```

To try the website without a server of your own, build it (`cd frontend && npm run build`) and run
`python ../scripts/demo_server.py` from `backend/`: a Bookend with made-up books on
http://127.0.0.1:7991, against the tests' stand-in Audiobookshelf. The screenshot above comes from
it.

The checks on every push to main (`.github/workflows/test.yml`), and how to run them here:

- Server: `ruff check bookend tests` (with security rules), `ruff format --check bookend tests`,
  `pytest`, and pip-audit for known advisories in the server's packages.
- Web: `npm run lint` (ESLint with React's hooks rules), `npm audit --audit-level=moderate`,
  `npm test`, `npm run build`.
- Docker (when the server or the Dockerfile changed): the image builds, starts, answers its health
  check, and runs as user 1000.

`.github/workflows/quality.yml` runs on each push, each release tag and weekly in the public
repository (and anywhere when started by hand with **Run workflow**), against a throwaway copy of
the demo walled off from the internet:
- gitleaks over the whole history;
- Semgrep;
- Trivy on the image;
- who each route answers: signed out every guarded route says 401, and kid (no admin, comics,
  music or saving) gets 403 on those routes (`.github/scripts/route_guard_check.py`);
- Schemathesis on every route, admin ones too;
- the ZAP baseline;
- Playwright with axe in light, dark and phone size;
- Lighthouse.

Its npm packages are in `quality/`, never in the app.

Each push checks only the parts it changed, and pushes of only Markdown, `docs/` (except
`docs/openapi.json`), licences or pictures start nothing; **Run workflow** on the Actions tab checks
everything. Dependabot opens a pull request each Monday when the server's or website's packages,
GitHub Actions or the Docker images have newer versions; nothing merges by itself.

A version tag (`v0.9.0`) runs `.github/workflows/release.yml`: it checks that the tag matches the
version in `backend/pyproject.toml` and `frontend/package.json` and has a CHANGELOG section, builds
the image for amd64 and arm64, publishes it to GitHub's registry and makes a GitHub release.

See [CONTRIBUTING.md](CONTRIBUTING.md) before sending a change.

### API description for other apps

`docs/openapi.json` (OpenAPI 3.1) describes the routes other apps may use: signing in (including
the code sign-in for TVs), the library, listening, reading, comics, collections, settings and
reports. Admin routes and the helpers behind Bookend's own pages are left out and may change.

Every server shows the same description, live: `http://<your-server>:7990/docs` is a readable page
(no sign-in needed) and `/openapi.json` is the file for tools.

Which routes are described, and the words, are in `backend/bookend/openapi.py`. After changing a
listed route, write the file again from the repo's top folder:

```sh
python scripts/export_openapi.py
```

`tests/test_openapi.py` fails when the file is out of date (`--check` does the same by hand).

The quality checks need every route, admin ones too, each marked with who may call it
(`x-admin-only`, and `x-needs` for comics, music and saving). That full description isn't published
or served; print it with:

```sh
cd backend
python -m bookend.openapi > bookend-api.json
```

## Roadmap

Docker comes first. Packages for Windows, macOS, Linux, NAS app stores and FreeBSD are planned in
[docs/PLATFORMS.md](docs/PLATFORMS.md).

## License

GPL-3.0-or-later: see [LICENSE](LICENSE). Bookend includes other people's code under their own
licenses (the ebook reader foliate-js, pdf.js and others): see [THIRD_PARTY.md](THIRD_PARTY.md).
