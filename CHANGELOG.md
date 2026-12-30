# Changelog

What changes in each version of Bookend's server and website. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/) (0.x while it's a beta).

## [Unreleased]

## [0.9.1] - Unreleased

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

[Unreleased]: https://github.com/mrjustinstudio/bookend/compare/v0.9.0...HEAD
[0.9.0]: https://github.com/mrjustinstudio/bookend/releases/tag/v0.9.0
