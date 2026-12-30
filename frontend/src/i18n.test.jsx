import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import {
  LANGUAGE_NAMES, N, TRANSLATED, currentLanguage, dateLocale, fileFor, labels, midSentence, pickLanguage,
  setLanguage, spokenAs, startingLanguage, t, tp,
} from './i18n.js';
import { keysIn } from '../scripts/i18n-keys.mjs';
import App from './App.jsx';

afterEach(async () => {
  await setLanguage('en');
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

describe('t and tp in English', () => {
  it('give the English back, filled in', () => {
    expect(t('Save')).toBe('Save');
    expect(t('Remove {name}?', { name: 'Dune' })).toBe('Remove Dune?');
    expect(t('Keep {missing}')).toBe('Keep {missing}');
    expect(N('Recently added')).toBe('Recently added');
  });

  it('count with English rules', () => {
    expect(tp(1, '{n} book', '{n} books')).toBe('1 book');
    expect(tp(2, '{n} book', '{n} books')).toBe('2 books');
    expect(tp(0, '{n} book', '{n} books')).toBe('0 books');
    expect(tp(1200, '{n} book', '{n} books')).toBe('1,200 books');
  });

  it('can put an element in a sentence', () => {
    const out = t('Read the {page}.', { page: <a href="/privacy">privacy page</a> });
    expect(out.props.children).toHaveLength(3);
  });

  it('reads words kept outside a component when they’re shown', () => {
    const table = labels({ book: N('Book'), count: 3, value: 'system' });
    expect(table.book).toBe('Book');
    expect(table.count).toBe(3);
    expect(table.value).toBe('system');
  });

  it('only loads files that exist', () => {
    expect(fileFor('xx-XX')).toBeNull();
    expect(fileFor(null)).toBeNull();
    expect(spokenAs('it')).toBe('en');
    expect(dateLocale()).toBeUndefined();
  });
});

describe('which language', () => {
  it('has a file for each of the five languages but English', () => {
    expect(TRANSLATED.sort()).toEqual(['de', 'es', 'fr', 'pt-BR']);
    expect(Object.keys(LANGUAGE_NAMES).sort()).toEqual(['de', 'en', 'es', 'fr', 'pt-BR']);
    expect(fileFor('de-AT')).toBe('de');
    expect(fileFor('pt_BR')).toBe('pt-BR');
    expect(fileFor('pt-PT')).toBeNull();
  });

  it('uses the account’s, else the browser’s, else English', () => {
    expect(pickLanguage('fr', 'de-DE')).toBe('fr');
    expect(pickLanguage(null, 'de-DE')).toBe('de-DE');
    expect(pickLanguage('it', 'es-MX')).toBe('es-MX');
    expect(pickLanguage('en', 'de-DE')).toBe('en');
    expect(pickLanguage(null, '')).toBe('en');
  });

  it('remembers the last one used in this browser for the sign-in page', async () => {
    expect(startingLanguage()).toBe(navigator.language || 'en');
    await setLanguage('es-MX');
    expect(startingLanguage()).toBe('es-MX');
    expect(currentLanguage()).toBe('es');
    expect(document.documentElement.lang).toBe('es');
  });

  it('counts each number in a sentence on its own (no "1 marcados")', async () => {
    await setLanguage('pt-BR');
    const say = (finished) => tp(2,
      '{n} book came across: {finished}, {places}, {shelves} into collections, {bookmarks}.',
      '{n} books came across: {finished}, {places}, {shelves} into collections, {bookmarks}.', {
        finished: tp(finished, '{n} marked finished', '{n} marked finished'),
        places: tp(1, '{n} place', '{n} places'),
        shelves: 0,
        bookmarks: tp(0, '{n} bookmark', '{n} bookmarks'),
      });
    expect(say(1)).toContain('1 marcado como concluído,');
    expect(say(3)).toContain('3 marcados como concluídos,');
  });

  it('shows German words, dates and nouns the German way', async () => {
    await setLanguage('de-DE');
    expect(currentLanguage()).toBe('de');
    expect(document.documentElement.lang).toBe('de');
    expect(dateLocale()).toBe('de');
    expect(t('Sign out')).not.toBe('Sign out');
    expect(tp(1200, '{n} book', '{n} books')).toContain('1.200');
    expect(midSentence('Hörbücher')).toBe('Hörbücher');
    // A word list gives its marked words in German and its values as they are.
    const list = labels({ value: 'light', label: N('Sign out') });
    expect(list.label).toBe(t('Sign out'));
    expect(list.value).toBe('light');
    await setLanguage('es');
    expect(midSentence('Audiolibros')).toBe('audiolibros');
  });

  it('falls back to English for a language Bookend doesn’t have', async () => {
    await setLanguage('it-IT');
    expect(currentLanguage()).toBe('en');
    expect(t('Sign out')).toBe('Sign out');
  });
});

// Every translation file: only words the code uses, the same {values} as
// the English, and plural entries where tp() is used.
describe('translation files', () => {
  const dir = join(__dirname, 'locales');
  const files = readdirSync(dir).filter((f) => f.endsWith('.json'));

  function sources(folder) {
    return readdirSync(folder).flatMap((name) => {
      const path = join(folder, name);
      if (statSync(path).isDirectory()) return name === 'locales' ? [] : sources(path);
      // i18n.js itself: its comments hold examples, not words people see.
      return /\.(jsx?|mjs)$/.test(name) && !/\.test\./.test(name) && name !== 'i18n.js' ? [readFileSync(path, 'utf8')] : [];
    });
  }
  const used = new Set(sources(__dirname).flatMap(keysIn));

  it('finds the words the code uses', () => {
    expect(used.size).toBeGreaterThan(500);
    expect(files).toHaveLength(4);
  });

  it.each(files)('%s matches the code', (file) => {
    const words = JSON.parse(readFileSync(join(dir, file), 'utf8'));
    for (const key of used) expect(words[key], `${file} is missing "${key}"`).toBeTruthy();
    for (const [key, value] of Object.entries(words)) {
      expect(used.has(key), `${file}: "${key}" isn't in the code any more`).toBe(true);
      const plural = key.includes('|');
      const english = plural ? key.split('|')[1] : key;
      const values = new Set([...english.matchAll(/\{(\w+)\}/g)].map((m) => m[1]));
      if (plural) {
        expect(typeof value, `${file}: "${key}" needs one and other`).toBe('object');
        expect(value.other, `${file}: "${key}"`).toBeTruthy();
      }
      const theirs = plural ? Object.values(value || {}) : [value];
      for (const text of theirs) {
        if (!text) continue;
        expect(typeof text, `${file}: "${key}"`).toBe('string');
        for (const m of text.matchAll(/\{(\w+)\}/g)) {
          expect(values.has(m[1]), `${file}: "${key}" has {${m[1]}} the English doesn't`).toBe(true);
        }
      }
    }
  });
});

describe('the website in the account’s language', () => {
  function reply(status, body) {
    return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
  }

  it('switches to it after sign-in and asks the server for its words in it', async () => {
    const fetchMock = vi.fn((url) => {
      if (url === '/api/auth/status') return reply(200, { user: { id: 1, username: 'reader', is_admin: false, language: 'de' } });
      if (url === '/api/libraries') return reply(200, []);
      return reply(404, { detail: 'nope' });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    await waitFor(() => expect(document.documentElement.lang).toBe('de'));
    expect(currentLanguage()).toBe('de');
    // Its words are German now: the account button says so in German.
    expect(await screen.findAllByRole('button', { name: new RegExp(`^${t('Account: {name}', { name: 'reader' })}`) })).not.toHaveLength(0);
    expect(t('Account: {name}', { name: 'reader' })).toBe('Konto: reader');
    // Requests after the switch carry the language for the server's own words.
    await waitFor(() => expect(fetchMock.mock.calls.some(([, init]) => init.headers['Accept-Language'] === 'de')).toBe(true));
  });

  it('keeps the browser’s language when the account has none', async () => {
    vi.stubGlobal('fetch', vi.fn((url) => {
      if (url === '/api/auth/status') return reply(200, { user: { id: 1, username: 'reader', is_admin: false, language: null } });
      return reply(200, []);
    }));
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findAllByRole('button', { name: /^Account: reader/ })).not.toHaveLength(0);
    expect(currentLanguage()).toBe(spokenAs(navigator.language));
  });
});
