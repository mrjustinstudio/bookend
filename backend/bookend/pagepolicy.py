"""What Bookend's own pages may load (their Content-Security-Policy), for
main.py's headers and for the few pages the server writes whole.

Books open in the reader as blob: pages that inherit these rules, so a script
inside an ebook never runs: scripts only come from Bookend's own files. Styles
only come from Bookend's own files and blob: URLs too, never inline: React
sets styles through the DOM, which this allows, and the reader puts a book
page's own <style> blocks and style attributes back the same way
(frontend/public/foliate/restyle.js). Books' pictures and fonts come as blob:
URLs. Media may be a data: URL: the player plays a moment of built-in silence
to unlock audio on iPhones (sound can't run code).

frame-ancestors is 'self', not 'none': those blob: book pages inherit this
policy too, and Safari and every iPhone browser (WebKit) then refuse to show
them in the reader's own frame under 'none' ("Refused to load blob:... it does
not appear in the frame-ancestors directive"), so the book never opens. 'self'
still keeps every other site from framing Bookend.
"""

from __future__ import annotations

import base64
import hashlib
import re

STYLES = "style-src 'self' blob:"
PAGE_POLICY = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self'",
        STYLES,
        "img-src 'self' blob: data:",
        "font-src 'self' blob: data:",
        "media-src 'self' blob: data:",
        "connect-src 'self' blob: data:",
        "worker-src 'self' blob:",
        "frame-src 'self' blob:",
        "child-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'self'",
    )
)


STYLE_BLOCK = re.compile(r"<style>(.*?)</style>", re.S)


def for_page(page: str) -> str:
    """The page rules for a page the server writes whole (privacy, API docs,
    "Bookend can't start"): its own <style> blocks are allowed by their
    hashes, and nothing else inline is."""
    hashes = [
        "'sha256-" + base64.b64encode(hashlib.sha256(css.encode()).digest()).decode() + "'"
        for css in STYLE_BLOCK.findall(page)
    ]
    return PAGE_POLICY.replace(STYLES, " ".join([STYLES, *hashes]))
