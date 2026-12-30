# Translating Bookend

Bookend comes in English, Spanish, French, German and Portuguese (Brazil). A machine wrote the
four translations, so some of the wording will be off. Fixes and new languages are very welcome,
and you don't need to be a programmer to help.

## How it works

- English is written in the code, and each English sentence is its own key.
- Each language is one plain JSON file: the English on the left, your words on the right.
- A word or sentence missing from a file shows in English, so a half-done file is fine.
- Bookend fills in the values in braces, like `{title}` or `{n}`. Keep them as they are; you can
  move them around the sentence.

```json
{
  "Play": "Reproducir",
  "Remove {title}?": "¿Quitar {title}?"
}
```

## The files

| What | Where | Languages are named |
| --- | --- | --- |
| The website | `frontend/src/locales/` | `es.json`, `pt-BR.json` |
| The server's messages (errors and labels the website and apps show) | `backend/bookend/locales/` | `es.json`, `pt-BR.json` |

Name a new file after the language, adding the country only when the language differs by
country: `it.json`, `nl.json`, `pt-PT.json`, `zh-TW.json`. Someone who picks Mexican Spanish
(`es-MX`) gets `es-MX.json` if there is one, and `es.json` if not.

## Words that change with a number

Some keys hold two English forms joined by `|`: one for 1, and one for every other number. Give
your language's forms by name: `one`, `two`, `few`, `many` and `other`, as your language uses
them ([the list for each language](https://www.unicode.org/cldr/charts/latest/supplemental/language_plural_rules.html)).
`other` is always needed.

```json
{
  "{n} chapter|{n} chapters": { "one": "{n} capítulo", "other": "{n} capítulos" }
}
```

## Fix a word

1. Find the English in the right file (search for it).
2. Change the words on the right.
3. Send a pull request, or open an issue with the old and new wording.

## Add a language

1. Make the empty files. Each gets every key, with empty values, and empty values stay English.
   From the `frontend` folder, for the website:

   ```sh
   node scripts/i18n-check.mjs --write it
   ```

   From the top folder, for the server's messages:

   ```sh
   python scripts/i18n_check.py --write it
   ```

2. Add the language to `LANGUAGE_NAMES` in `frontend/src/i18n.js`, so it is offered, and to
   `LANGUAGES` in `backend/bookend/languages.py`, so an account can keep it.
3. Fill in what you can, and send a pull request. A maintainer can help with everything but
   the words themselves.

## Keep files up to date

When the English changes, run the same commands without `--write` to see what each file is
missing, and what it has that the code no longer uses. With `--write`, the file keeps every
translation that still matches, drops the old ones and adds the new keys empty.

The tests check every file. Each key must be in the code, each word the code uses must be in
every file, and a translation may only use the `{values}` its English has.

## For developers

- Website: `t('Save')`, `t('Remove {title}?', { title })` and
  `tp(count, '{n} book', '{n} books')` from `frontend/src/i18n.js`. Dates use `dateLocale()`.
- Words kept outside a component are marked `N('…')`, or kept in `labels({ … })`, and shown with
  `t()`.
- Server: `tr("…")`, `tr_n(count, "…", "…")` and `keep("…")` from `backend/bookend/words.py`.
  `tr()` follows the request's `Accept-Language`, which the website and the apps send. Log lines
  stay English.
- Write one key per whole sentence, with `{values}` for anything that changes. Never glue
  translated pieces together. Keys must be plain strings in quotes, so the check script finds
  them.
- The language is the one saved on the person's account (My account menu > Language on the
  website), else the browser's own.
