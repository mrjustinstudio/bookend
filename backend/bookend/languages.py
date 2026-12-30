"""The languages Bookend speaks, and the one each person picked.

A person's language is kept in ``accounts.app_settings`` (JSON), away from
the reading and player settings, so "Reset" on Settings never touches it.
Empty means "the same as this device": the website follows the browser and
the phone, Apple TV and car follow the device. A code Bookend doesn't know
(a newer Bookend's, or a damaged value) counts as empty, so it never stops
anyone signing in.
"""

from __future__ import annotations

import json

from .models import Account

# English first; each by its own code, as the phone and website files are.
LANGUAGES: tuple[str, ...] = ("en", "de", "es", "fr", "pt-BR")
_BY_LOWER = {code.lower(): code for code in LANGUAGES}


def known(code: object) -> str | None:
    """The language for a code ("pt-br" is "pt-BR"), or None."""
    if not isinstance(code, str):
        return None
    return _BY_LOWER.get(code.strip().replace("_", "-").lower())


def _settings(account: Account) -> dict:
    try:
        found = json.loads(account.app_settings or "{}")
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def of_account(account: Account) -> str | None:
    """The language this person picked, or None to follow their device."""
    return known(_settings(account).get("language"))


def set_for(account: Account, code: str | None) -> None:
    """Save a language (already checked with known()), or None for the device's."""
    settings = _settings(account)
    if code:
        settings["language"] = code
    else:
        settings.pop("language", None)
    account.app_settings = json.dumps(settings, sort_keys=True) if settings else None
