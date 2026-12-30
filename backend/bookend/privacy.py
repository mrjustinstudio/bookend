"""The privacy policy at /privacy: a plain page the server sends whole, open
to everyone without signing in and readable without JavaScript, so app
stores' checks (Google Play's, Apple's) see the policy itself rather than
the web app's empty shell."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from . import pagepolicy, urlbase

UPDATED = "30 December 2026"
CONTACT = "hello@mrjustin.studio"

PAGE = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bookend privacy policy</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style>
  body {{ margin: 0; background: #09090b; color: #d4d4d8;
         font: 16px/1.6 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
  main {{ max-width: 42rem; margin: 0 auto; padding: 2rem 1rem 3rem; }}
  h1 {{ color: #38bdf8; font-size: 1.75rem; margin: 0 0 .25rem; }}
  h2 {{ color: #f4f4f5; font-size: 1.15rem; margin: 2rem 0 .5rem; }}
  p, li {{ margin: .4rem 0; }}
  ul {{ padding-left: 1.25rem; }}
  a {{ color: #38bdf8; }}
  .small {{ color: #a1a1aa; font-size: .9rem; }}
</style>
</head>
<body>
<main>
<h1>Bookend privacy policy</h1>
<p class="small">Last updated {UPDATED}. This policy covers the Bookend apps for Android and iPhone and
the Bookend web app.</p>

<p>Bookend is a reader and player for a family's own book library. The library and Bookend's server
run on the family's own computer, next to Audiobookshelf (and Kavita, for comics). The app talks only
to the Bookend server you sign in to. Bookend's makers don't run a service, and nothing about you
reaches them.</p>

<h2>No ads, no tracking</h2>
<ul>
  <li>No ads, no analytics and no tracking.</li>
  <li>No advertising ID: the Android app doesn't ask for it.</li>
  <li>No data is sold, and no data is shared with anyone.</li>
  <li>No sign-up and no payments: the person who runs the server makes the accounts.</li>
</ul>

<h2>What the app sends, and where</h2>
<p>Only to your own Bookend server, over an encrypted connection (HTTPS; plain connections are allowed
only to addresses on your home network):</p>
<ul>
  <li>Your user name and password when you sign in. The server checks them with Audiobookshelf and
    doesn't keep the password.</li>
  <li>Requests for books, covers and audio.</li>
  <li>Your listening and reading place, so your other devices pick up where you left off.</li>
  <li>Bookmarks you make, with their notes.</li>
</ul>

<h2>What is kept on your phone</h2>
<ul>
  <li>Your server's address and your sign-in token, in the phone's secure storage (the Android
    Keystore, or the iPhone's Keychain). Signing out deletes the token.</li>
  <li>Books you save to the phone for listening offline, with their covers.</li>
  <li>A small list of those saved books, and any listening place not yet sent to the server (it is sent
    the next time the phone reaches the server).</li>
</ul>
<p>Removing a saved book deletes it from the phone. Uninstalling the app deletes everything above.
Playing in the background is only for playing books, and the app doesn't use the microphone.</p>

<h2>What is kept on your server</h2>
<ul>
  <li>Your Audiobookshelf user name and kind of account.</li>
  <li>A sign-in for each device you use, so you stay signed in. Unused devices are signed out after a
    while.</li>
  <li>Your settings, such as playback speed and how books look, and your place in each comic.</li>
  <li>Your Send-to-Kindle address, if you save one on My account, and the language you pick.</li>
  <li>Collections you make, and the covers you pick for books, comics and collections.</li>
  <li>Pictures you put up as covers, stripped of their metadata (such as where a photo was taken).
    Everyone who can see that book, comic or collection can use them, but who put them up is never
    shown.</li>
  <li>Problems you report about a book, with your user name, so the admins can fix them.</li>
  <li>A log of sign-ins, failed sign-ins and errors, with the network address they came from. The log
    is limited in size, so old lines drop off.</li>
  <li>Your listening and reading progress, and your bookmarks in audiobooks with their notes, kept in
    Audiobookshelf on the same server (so its own apps show them too).</li>
  <li>Your bookmarks in ebooks, with their notes.</li>
  <li>Backups of what Bookend keeps (the things above, not your books, progress or pictures), in the
    server's own folder. Bookend makes one a day and keeps the newest seven unless the person who runs
    your server changes that, and they can make and delete backups.</li>
</ul>
<p>To find a book's details and chapters, the server can look the book up on Audible and Audnexus, and
for a book whose file has no description, on Open Library. It sends only the book's title, author,
ISBN and Audible number, never anything about you.</p>
<p>To work out books' age ratings (Kids, Teen or Adult, which the person who runs your server can use
to limit what each person sees), the server looks books up on Open Library, and on Google Books if
they add a Google Books key. It sends only the book's title and ISBN. Your own highest rating, if
you have one, is kept on your server with your account.</p>
<p>If the person who runs your server connects Navidrome for music, the music plays from their own
Navidrome through your server, and the server tells Navidrome which songs are playing and which were
heard, so its play counts and Recently played lists work. Navidrome sees one account that the server
signs in as, not who you are. Bookend keeps no record of what you listen to.</p>
<p>When you use Send to Kindle, the server emails the book's file to your Send-to-Kindle address
through the mail account the person who runs your server set up, and Amazon puts it in your Kindle
library. Nothing else about you is sent, and Bookend gets nothing back from Amazon.</p>
<p>Once a day the server asks GitHub, where Bookend is published, whether a newer version is out, so
the person who runs it can be told. The request carries nothing about you or your library, and they
can turn it off.</p>

<p>If you move over from BookLore or Grimmory, the server signs in to it once with the user name and
password you type, reads your shelves, finished books, places and bookmarks, and forgets the password.
It keeps a note of each move-over (what came across and what didn't) so you can undo it, until you
delete your account.</p>

<h2>Getting a copy of your data</h2>
<p>On My account, under Your data, you can download everything Bookend keeps about you, as one JSON
file or as CSV files in a zip: your account, settings, places, bookmarks, collections, the devices
you're signed in on, the problems you reported and your move-overs, with your progress and audiobook
bookmarks from Audiobookshelf. Passwords and sign-in keys are never in it.</p>

<h2>Deleting your account</h2>
<p>On My account (in the app: More, then My account), Delete my account removes your account from
Bookend and from Audiobookshelf, with your progress, bookmarks, settings, collections and reports.
Pictures you put up as covers stay for the others, with nothing linking them to you. It asks for your
password first and can't be undone. The person who runs your server can also remove accounts.
Backups made before then still hold your Bookend settings until they are deleted (daily backups are
replaced after a week unless the person who runs your server keeps more).</p>

<h2>Changes</h2>
<p>If this policy changes, this page will show the new version and its date.</p>

<h2>Contact</h2>
<p>Bookend is made by its maintainers. For questions about this policy, email
<a href="mailto:{CONTACT}">{CONTACT}</a>. For questions about your account or your library, ask
the person who runs your Bookend server.</p>

<p class="small"><a href="/">Back to Bookend</a></p>
</main>
</body>
</html>
"""


def add_privacy_page(app: FastAPI) -> None:
    """Register /privacy (and /privacy/) ahead of the web app's catch-all."""

    @app.get("/privacy", include_in_schema=False)
    @app.get("/privacy/", include_in_schema=False)
    def privacy() -> HTMLResponse:
        page = urlbase.in_html(PAGE)
        return HTMLResponse(
            page,
            headers={
                "Cache-Control": "public, max-age=3600",
                "Content-Security-Policy": pagepolicy.for_page(page),
            },
        )
