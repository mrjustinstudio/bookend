import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router';
import { api } from '../api.js';
import { t } from '../i18n.js';
import { BookGrid } from '../components/BookCard.jsx';
import SearchArea, { NothingFound, SearchButton, useSearching, useTypeToSearch } from '../components/Searching.jsx';
import { SEARCH_BOX_ID } from '../components/Shortcuts.jsx';
import { SeriesGrid } from './Comics.jsx';

// Other apps (Requestarr) link here as /search?q=<title>, and may add
// &kind=audiobook, ebook or comic to say which one they mean.
export const KINDS = ['audiobook', 'ebook', 'comic'];

// Looks in every library at once and puts the answers together; with
// `comics`, Kavita's comics too (a comic search that fails leaves them out).
export async function searchEverywhere(q, { comics = false } = {}) {
  const [libs, comicsFound] = await Promise.all([
    api('/libraries'),
    comics ? api(`/comics/search?${new URLSearchParams({ q })}`).catch(() => []) : [],
  ]);
  const answers = await Promise.all(
    libs.map(async (lib) => ({ lib, r: await api(`/libraries/${lib.id}/search?${new URLSearchParams({ q })}`) })),
  );
  const books = [];
  const series = [];
  const authors = [];
  const seen = new Set();
  for (const { lib, r } of answers) {
    for (const b of r.books) {
      if (!seen.has(b.id)) {
        seen.add(b.id);
        books.push(b);
      }
    }
    for (const s of r.series) series.push({ ...s, library_id: lib.id, library: lib.name });
    for (const a of r.authors) {
      if (!authors.some((x) => x.id === a.id)) authors.push(a);
    }
  }
  return { books, series, authors, comics: comicsFound };
}

// A title as titles are compared: small letters, no accents, apostrophes or
// other punctuation ("&" is "and"), and no "The" in front.
export function plainTitle(text) {
  return (text || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/['’‘`]/g, '')
    .replace(/&/g, ' and ')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
    .replace(/^the /, '');
}

// The page a link for `words` means: the one result with that very title (with
// its subtitle or without), of that kind when the link names one. Several, or
// none, and the results show instead.
export function onlyMatch(result, words, kind = null) {
  const want = plainTitle(words);
  if (!want) return null;
  const same = (title) => plainTitle(title) === want;
  const books = kind === 'comic' ? [] : result.books.filter((b) =>
    (same(b.title) || (b.subtitle && same(`${b.title} ${b.subtitle}`)))
    && (kind !== 'audiobook' || b.has_audio)
    && (kind !== 'ebook' || Boolean(b.ebook_format)));
  const comics = kind === 'audiobook' || kind === 'ebook' ? [] : (result.comics || []).filter((c) => same(c.name));
  const pages = [...books.map((b) => `/book/${b.id}`), ...comics.map((c) => `/comics/series/${c.id}`)];
  return pages.length === 1 ? pages[0] : null;
}

export default function Search({ user }) {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const asked = params.get('q') || '';
  const kind = KINDS.includes(params.get('kind')) ? params.get('kind') : null;
  // Words typed here (the address keeps them for Back) never open a book by
  // themselves; a link from another app may. Typing searches as you type.
  const typed = Boolean(location.state && location.state.typed);
  const [q, setQ] = useState(asked);
  const [shown, setShown] = useState(asked);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const search = useSearching();
  const { run, stop } = search;
  const comics = Boolean(user && user.sees_comics);
  // The words this page last put in the address, so typing doesn't search.
  const written = useRef(null);
  const box = useRef(null);
  // Came here with / or Ctrl/⌘ K (components/Shortcuts.jsx): ready to type.
  const focusSearch = Boolean(location.state && location.state.focusSearch);
  useEffect(() => {
    if (focusSearch && box.current) box.current.focus();
  }, [focusSearch, location.key]);

  // The address changed from outside (a link, the menu's Search): the box and
  // the results follow it. Typing changes it too, and that leaves them be.
  if (shown !== asked) {
    setShown(asked);
    if (!typed && q !== asked) {
      setQ(asked);
      setResult(null);
      setError(null);
    }
  }

  // Starts a search; whoever calls this has taken the old answer away.
  const look = useCallback((words, link, least) => {
    run({ words, least }, () => searchEverywhere(words, { comics }), (r) => {
      const page = link ? onlyMatch(r, words, link.kind) : null;
      // In place of this page, so Back leaves for where the link was.
      if (page) navigate(page, { replace: true });
      else setResult(r);
    }, setError);
  }, [run, comics, navigate]);

  const typing = useTypeToSearch((words, { least }) => {
    setResult(null);
    setError(null);
    look(words, null, least);
  }, () => {
    stop();
    setResult(null);
    setError(null);
  });
  const { cancel: cancelTyping } = typing;

  useEffect(() => {
    // Typed here since the page opened: the typing searches.
    if (typed && written.current !== null) return;
    if (written.current === asked) return;
    written.current = asked;
    // Words typed a moment ago aren't looked for after all.
    cancelTyping();
    const words = asked.trim();
    if (words) look(words, typed ? null : { kind });
    else stop();
  }, [asked, kind, typed, look, stop, cancelTyping]);

  const type = (value) => {
    setQ(value);
    written.current = value;
    setParams(value ? { q: value } : {}, { replace: true, state: { typed: true } });
    typing.typed(value);
  };

  const submit = (e) => {
    e.preventDefault();
    typing.now(q);
  };

  const nothing = result && !result.books.length && !result.series.length && !result.authors.length
    && !(result.comics || []).length;
  return (
    <div className="space-y-5">
      <h1 className="sr-only">{t('Search')}</h1>
      <form onSubmit={submit} className="flex max-w-2xl gap-2">
        <input ref={box} id={SEARCH_BOX_ID} className="field" type="search" placeholder={t('Title, author or series')} aria-label={t('Search')}
          value={q} onChange={(e) => type(e.target.value)} />
        <SearchButton searching={search.searching} disabled={!q.trim()} />
      </form>
      <SearchArea search={search} shape="books" />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {nothing && <NothingFound words={search.words} />}
      {result && result.authors.length > 0 && (
        <section className="space-y-2">
          <h2 className="font-medium">{t('Authors')}</h2>
          <ul className="flex flex-wrap gap-2">
            {result.authors.map((a) => (
              <li key={a.id}><Link className="btn-quiet" to={`/author/${a.id}`}>{a.name}</Link></li>
            ))}
          </ul>
        </section>
      )}
      {result && result.series.length > 0 && (
        <section className="space-y-2">
          <h2 className="font-medium">{t('Series')}</h2>
          <ul className="flex flex-wrap gap-2">
            {result.series.map((s) => (
              <li key={`${s.library_id}-${s.id}`}>
                <Link className="btn-quiet" to={`/series/${s.library_id}/${s.id}`}>{s.name}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {result && result.books.length > 0 && (
        <section className="space-y-2">
          <h2 className="font-medium">{t('Books')}</h2>
          <BookGrid books={result.books} />
        </section>
      )}
      {result && (result.comics || []).length > 0 && (
        <section className="space-y-2">
          <h2 className="font-medium">{t('Comics')}</h2>
          <SeriesGrid items={result.comics} />
        </section>
      )}
    </div>
  );
}
