"""What the server says to people, in their language (as in Requestarr).

English is written in the code and is its own key, as on the website
(frontend/src/i18n.js):

    tr("Couldn't find that book.")                  # the words now
    tr("{name} isn't connected.", name="Kavita")    # with a value
    tr_n(3, "{n} book", "{n} books")                # by number
    keep("Open")                                    # words kept at module
                                                    # level, put through tr()
                                                    # where they're sent

tr() gives the words in the language this request asked for: the website,
the phone, the Apple TV and the car send theirs as Accept-Language
(RequestLanguage below). Each other language is a file in bookend/locales/
(es.json): English to theirs, and for tr_n an object by plural form under
the key "one|other". Words a file doesn't have stay English, and so does a
language Bookend doesn't have. scripts/i18n_check.py lists what each file
is missing; TRANSLATING.md says how to add a language.
"""

from __future__ import annotations

import json
import re
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

LOCALES = Path(__file__).resolve().parent / "locales"
VALUE = re.compile(r"\{(\w+)\}")
TAG = re.compile(r"^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8})?$")

# The language this request asked for, or None (English).
LANGUAGE: ContextVar[str | None] = ContextVar("bookend_language", default=None)


def file_for(language: str | None) -> str | None:
    """The file for a language code (es-MX): its own, else its language's
    (es). None for English or a language Bookend doesn't have."""
    if not language:
        return None
    whole = language.replace("_", "-")
    for code in (whole, whole.split("-")[0]):
        if not code or code.lower() == "en" or not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?", code):
            continue
        if (LOCALES / f"{code}.json").is_file():
            return code
    return None


@lru_cache(maxsize=16)
def _table(code: str | None) -> dict:
    if not code:
        return {}
    try:
        data = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def plural_form(code: str | None, n: int) -> str:
    """CLDR's plural form for whole numbers in Bookend's languages; others
    count like English."""
    lang = (code or "en").split("-")[0]
    if lang in ("fr", "pt") and code != "pt-PT":
        return "one" if n in (0, 1) else "other"
    return "one" if n == 1 else "other"


def _fill(template: str, values: dict) -> str:
    def one(m: re.Match) -> str:
        name = m.group(1)
        if name not in values or values[name] is None:
            return m.group(0)
        return str(values[name])

    return VALUE.sub(one, template)


def words_in(language: str | None, text: str, **values) -> str:
    """The words in one language (None: English)."""
    theirs = _table(file_for(language)).get(text)
    return _fill(theirs if isinstance(theirs, str) and theirs else text, values)


def words_n_in(language: str | None, count: int, one: str, other: str, **values) -> str:
    code = file_for(language)
    template = one if count == 1 else other
    theirs = _table(code).get(f"{one}|{other}")
    if isinstance(theirs, dict):
        form = plural_form(code, count)
        picked = theirs.get(form) or theirs.get("other")
        if isinstance(picked, str) and picked:
            template = picked
    return _fill(template, {"n": f"{count:,}" if code is None else count, **values})


def tr(text: str, **values) -> str:
    """The words now, in this request's language."""
    return words_in(LANGUAGE.get(), text, **values)


def tr_n(count: int, one: str, other: str, **values) -> str:
    return words_n_in(LANGUAGE.get(), count, one, other, **values)


def keep(text: str) -> str:
    """Marks words kept at module level, for tr() where they're sent."""
    return text


def from_header(value: str | None) -> str | None:
    """The first language of an Accept-Language header: "es-MX,es;q=0.9"
    gives "es-MX"."""
    first = (value or "").split(",")[0].split(";")[0].strip()
    return first if TAG.match(first) else None


class RequestLanguage:
    """Sets LANGUAGE from each request's Accept-Language header."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        header = next((v for k, v in scope.get("headers", []) if k == b"accept-language"), b"")
        token = LANGUAGE.set(from_header(header.decode("latin-1")))
        try:
            await self.app(scope, receive, send)
        finally:
            LANGUAGE.reset(token)


HELPERS = {"tr": 1, "keep": 1, "tr_n": 2, "words_in": 2, "words_n_in": 3}


def keys_in_code(root: Path | None = None) -> set[str]:
    """Every key the code uses: tr("…") and keep("…"), and tr_n(n, "…", "…")
    as "one|other" (scripts/i18n_check.py and the tests read it)."""
    import ast

    root = root or Path(__file__).resolve().parent
    found: set[str] = set()
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if name not in HELPERS:
                continue
            args = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if name == "keep" and len(node.args) != 1:
                continue
            if name in ("tr", "keep") and args:
                found.add(args[0])
            elif name == "words_in" and args:
                found.add(args[0])
            elif name in ("tr_n", "words_n_in") and len(args) >= 2:
                found.add(f"{args[0]}|{args[1]}")
    # "{a} {b}": nothing to translate.
    return {k for k in found if re.search(r"[^\W\d_]", VALUE.sub("", k))}
