"""The server's own words in each language (bookend/words.py)."""

import json
import re

import pytest

from bookend import words
from bookend.words import LOCALES, file_for, from_header, keys_in_code, plural_form, words_in, words_n_in


def test_english_is_the_code():
    assert words_in(None, "Couldn't find that book.") == "Couldn't find that book."
    assert words_in("en-GB", "{name} isn't connected.", name="Kavita") == "Kavita isn't connected."
    assert words_in(None, "Keep {missing}") == "Keep {missing}"
    assert words_n_in(None, 1, "{n} book", "{n} books") == "1 book"
    assert words_n_in(None, 1200, "{n} book", "{n} books") == "1,200 books"


def test_unknown_or_odd_languages_stay_english():
    for code in (None, "", "en", "xx", "it-IT", "../de", "de/../../x", "a" * 40):
        assert file_for(code) is None, code
        assert words_in(code, "Save") == "Save"


def test_reads_the_header():
    assert from_header("es-MX,es;q=0.9,en;q=0.8") == "es-MX"
    assert from_header("pt_BR") == "pt_BR"
    assert from_header("") is None
    assert from_header("*") is None
    assert from_header("de;q=0.9") == "de"


def test_plural_forms():
    assert plural_form("fr", 0) == "one"
    assert plural_form("pt-BR", 1) == "one"
    assert plural_form("de", 0) == "other"
    assert plural_form("es", 1) == "one"


@pytest.mark.parametrize("code", ["de", "es", "fr", "pt-BR"])
def test_each_language_has_a_file(code):
    assert file_for(code) == code
    assert file_for(code.lower() if code != "pt-BR" else "pt-BR") == code


def test_files_match_the_code():
    used = keys_in_code()
    assert "That came from another site, so Bookend turned it down." in used
    for path in sorted(LOCALES.glob("*.json")):
        table = json.loads(path.read_text(encoding="utf-8"))
        for key, value in table.items():
            assert key in used, f"{path.name}: {key!r} isn't in the code any more"
            plural = "|" in key
            english = key.split("|")[1] if plural else key
            names = set(re.findall(r"\{(\w+)\}", english)) | ({"n"} if plural else set())
            theirs = list(value.values()) if plural and isinstance(value, dict) else [value]
            for text in theirs:
                if not text:
                    continue
                assert isinstance(text, str), f"{path.name}: {key!r}"
                for name in re.findall(r"\{(\w+)\}", text):
                    assert name in names, f"{path.name}: {key!r} has {{{name}}} the English doesn't"


def test_a_reply_follows_accept_language(client):
    # The cross-site guard answers in the language the request asked for.
    english = client.post("/api/auth/logout", headers={"sec-fetch-site": "cross-site"})
    assert english.status_code == 403
    assert english.json()["detail"] == "That came from another site, so Bookend turned it down."
    german = client.post(
        "/api/auth/logout", headers={"sec-fetch-site": "cross-site", "accept-language": "de-DE,de;q=0.9"}
    )
    assert german.status_code == 403
    expected = words_in("de", "That came from another site, so Bookend turned it down.")
    assert german.json()["detail"] == expected
    assert words.LANGUAGE.get() is None
