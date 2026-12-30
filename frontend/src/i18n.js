// The website's words in other languages, as in the phone app and Requestarr:
//   t('Save')                                  → the word, translated
//   t('Remove {name}?', { name: book.title })  → with a value filled in
//   t('Read the {page}.', { page: <Link …/> }) → a value can be an element
//   tp(count, '{n} book', '{n} books')         → by number, with {n}
//   N('Recently added')                        → marks words kept outside a
//                                                 component; call t() where
//                                                 they're shown
//   labels({ book: N('Book') })                → an object whose words come
//                                                 out translated when read
// English is written in the code. Each other language is a file in
// locales/ (es.json, pt-BR.json), loaded only when it's picked; words a file
// doesn't have stay English. scripts/i18n-check.mjs lists what each file is
// missing; TRANSLATING.md says how to add a language.
//
// Which language: the one saved on the signed-in person's account (My
// account menu > Language, or More > Language on the phone), else the
// browser's. Before sign-in, the last one used in this browser.
import { Fragment, cloneElement, createElement, isValidElement, useSyncExternalStore } from 'react';

const FILES = import.meta.glob('./locales/*.json', { import: 'default' });
const SAVED = 'bookend-language';

// The languages the website's words come in, besides English.
export const TRANSLATED = Object.keys(FILES).map((path) => path.slice('./locales/'.length, -'.json'.length));

// Each language by its own name, for a list to pick from (the phone's too).
export const LANGUAGE_NAMES = {
  en: 'English',
  es: 'Español',
  fr: 'Français',
  de: 'Deutsch',
  'pt-BR': 'Português (Brasil)',
};

let words = {};
let language = 'en';
let plural = new Intl.PluralRules('en');
const listeners = new Set();

// The file for a language code (es-MX): its own, else its language's.
export function fileFor(code) {
  if (!code) return null;
  const whole = String(code).replace('_', '-');
  return [whole, whole.split('-')[0]].find((c) => TRANSLATED.includes(c)) || null;
}

// The language a code is spoken in here (de-AT is 'de'; one the website
// lacks is English).
export function spokenAs(code) {
  return fileFor(code) || 'en';
}

export function currentLanguage() {
  return language;
}

export function browserLanguage() {
  return (typeof navigator !== 'undefined' && navigator.language) || 'en';
}

// The account's language when the website has it, else the browser's. A
// code from a newer server, or none, never stops the page.
export function pickLanguage(wanted, browser = browserLanguage()) {
  if (wanted === 'en') return 'en';
  return fileFor(wanted) || browser || 'en';
}

export async function setLanguage(code) {
  const file = fileFor(code);
  let next = {};
  if (file) {
    try {
      next = (await FILES[`./locales/${file}.json`]()) || {};
    } catch {
      next = {};
    }
  }
  const was = language;
  words = next;
  language = file && Object.keys(next).length ? file : 'en';
  plural = new Intl.PluralRules(language);
  if (typeof document !== 'undefined') document.documentElement.lang = language;
  try {
    if (code) localStorage.setItem(SAVED, code);
  } catch {
    // private browsing: the next visit starts from the browser's language
  }
  if (language !== was) listeners.forEach((f) => f());
  return language;
}

// Before anyone is signed in: the last language used in this browser, else
// the browser's own.
export function startingLanguage() {
  try {
    const saved = localStorage.getItem(SAVED);
    if (saved) return saved;
  } catch {
    // ignore
  }
  return browserLanguage();
}

function fill(text, vars) {
  if (!vars) return text;
  const parts = text.split(/\{(\w+)\}/);
  if (parts.length === 1) return text;
  let rich = false;
  const out = parts.map((part, i) => {
    if (i % 2 === 0) return part;
    const value = vars[part];
    if (value === undefined || value === null) return `{${part}}`;
    if (isValidElement(value)) {
      rich = true;
      return cloneElement(value, { key: i });
    }
    return String(value);
  });
  return rich ? createElement(Fragment, null, ...out) : out.join('');
}

export function t(text, vars) {
  const theirs = words[text];
  return fill(typeof theirs === 'string' && theirs ? theirs : text, vars);
}

export function tp(count, one, other, vars) {
  const theirs = words[`${one}|${other}`];
  let text = count === 1 ? one : other;
  if (theirs && typeof theirs === 'object') {
    text = theirs[plural.select(count)] || theirs.other || text;
  }
  // A missing count shows as it is rather than breaking the page.
  const n = typeof count === 'number' ? count.toLocaleString(language) : String(count);
  return fill(text, { n, ...vars });
}

// A label ("Audiobooks") used as a word inside a sentence: lowercase, except
// in languages that write nouns with a capital (German).
const CAPITAL_NOUNS = new Set(['de', 'lb']);

export function midSentence(word) {
  if (word === undefined || word === null) return word;
  return CAPITAL_NOUNS.has(language.split('-')[0]) ? String(word) : String(word).toLowerCase();
}

// A date's locale for toLocaleDateString and toLocaleString: the browser's
// own in English (as before), else the language in use.
export function dateLocale() {
  return language === 'en' ? undefined : language;
}

// Every word marked with N(), so labels() translates only those and leaves
// values such as 'system' or '#ffffff' alone.
const MARKED = new Set();

export function N(text) {
  MARKED.add(text);
  return text;
}

// For objects of words kept outside components (KIND_LABEL[kind]): each
// word marked with N() is translated when it's read; other values (ids,
// colours, settings) come back as they are.
export function labels(table) {
  return new Proxy(table, {
    get(target, key, receiver) {
      const value = Reflect.get(target, key, receiver);
      return typeof value === 'string' && MARKED.has(value) ? t(value) : value;
    },
  });
}

function subscribe(f) {
  listeners.add(f);
  return () => listeners.delete(f);
}

// The language in use; a component that calls it draws again when it
// changes.
export function useLanguage() {
  return useSyncExternalStore(subscribe, currentLanguage, currentLanguage);
}
