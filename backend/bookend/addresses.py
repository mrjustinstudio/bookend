"""Is this a web address? http or https, with a real host name or IP address.

Used wherever an admin types an address (Navidrome, BookLore) or Bookend reads one from its
settings (Audiobookshelf, Kavita, Bindarr), so an address that isn't one is turned down with
words that say so, never a crash further on.
"""

from __future__ import annotations

import ipaddress
import re

import httpx

# One label of a host name: letters, digits, - and _ (Docker service names use _), not starting
# or ending with -. A whole name is labels joined by dots, maybe with a dot at the end.
_LABEL = r"[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?"
_HOST = re.compile(rf"{_LABEL}(?:\.{_LABEL})*\.?")


def web_address(text: str | None) -> httpx.URL | None:
    """The address, read, when it's http(s) with a host name or IP address; None if not."""
    try:
        url = httpx.URL((text or "").strip())
        host = url.raw_host.decode("ascii")  # a name in other letters is in its xn-- form here
        port = url.port
    except (httpx.InvalidURL, ValueError, UnicodeError, TypeError):
        return None
    if url.scheme not in ("http", "https") or not host or (port is not None and not 0 < port < 65536):
        return None
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        if not _HOST.fullmatch(host):
            return None
    return url
