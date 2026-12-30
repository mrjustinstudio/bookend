# Security

## Reporting a problem

Please report security problems privately, not in a public issue. Either:

- on GitHub, under **Security** > **Report a vulnerability**
  ([report one here](https://github.com/mrjustinstudio/bookend/security/advisories/new)), or
- by email to **hello@mrjustin.studio**.

Say what you found, which version (it's on **My account**, or in `docker logs`), and how to see it
happen. You'll get a reply within a week; once it's fixed, the CHANGELOG says so, with thanks if
you want them.

## Versions that get fixes

Bookend is a beta (0.x). Fixes go into the newest release only, so please update before
reporting: `docker compose pull`, then `docker compose up -d`.

## What counts

Anything that lets someone:

- use Bookend without signing in, or act as someone else;
- see or change books, places, collections or settings they shouldn't;
- read the keys or passwords stored in Bookend (Audiobookshelf, Kavita, Bindarr, the mail account);
- run scripts in Bookend's pages, for example from inside an ebook;
- reach other machines through Bookend.

Not in scope: problems in Audiobookshelf or Kavita themselves (report those to them), and the
known limits in the README's Security section.
