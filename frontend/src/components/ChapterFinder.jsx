import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { formatClock, formatDuration } from '../format.js';
import SearchArea, { bookWords, LEAST_MS, NothingFound, SearchButton, useSearching } from './Searching.jsx';

// Audible's stores Audnexus knows, for books matched in another country.
const REGIONS = [
  ['us', 'United States'], ['uk', 'United Kingdom'], ['ca', 'Canada'], ['au', 'Australia'],
  ['de', 'Germany'], ['fr', 'France'], ['es', 'Spain'], ['it', 'Italy'], ['in', 'India'], ['jp', 'Japan'],
];

function chaptersNow(book) {
  if (book.chapters === 0) return 'This book has no chapters now.';
  if (book.chapters === 1) return 'This book has one chapter now.';
  return `This book has ${book.chapters} chapters now. Saving replaces them.`;
}

function filesText(book) {
  const kind = book.file_types.length ? book.file_types.join(', ').toUpperCase() : 'audio';
  return `${book.files} ${kind} file${book.files === 1 ? '' : 's'}`;
}

function seconds(n) {
  return `${Math.round(n * 10) / 10} s`;
}

// One Audible match's length next to the file's.
export function matchLength(m, duration, warnPercent) {
  if (!m.length) return { text: 'Audible doesn’t say how long this one is.', warn: true };
  const off = m.percent_off;
  const apart = off === null ? '' : off === 0 ? ', the same length' : `, ${Math.abs(off)}% apart`;
  return {
    text: `Audible ${formatDuration(m.length)} · your file ${formatDuration(duration)}${apart}`,
    warn: off === null || Math.abs(off) > warnPercent,
  };
}

// Find chapters for one audiobook: Audible's list, looked up through
// Audiobookshelf and fitted to the file, shown first. A book without an ASIN
// is looked for on Audible by title and author, and the closest match in
// length is picked to start with. Only "Save chapters" changes the book
// (admins only).
export default function ChapterFinder({ itemId, onSaved, onClose }) {
  const [data, setData] = useState(null);
  const [asin, setAsin] = useState('');
  const [region, setRegion] = useState('us');
  const [way, setWay] = useState('as_is');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(null);
  // Finding the book on Audible.
  const [searchOpen, setSearchOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [author, setAuthor] = useState('');
  const [found, setFound] = useState(null);
  const [searchError, setSearchError] = useState(null);
  const [picked, setPicked] = useState(null);
  const [keepAsin, setKeepAsin] = useState(false);
  const heading = useRef(null);
  // Two searches: the book on Audible, and one ASIN's chapters. Each shows
  // only its newest answer, when picks come quicker than answers.
  const matches = useSearching();
  const lookup = useSearching();
  const { run: runSearch, stop: stopSearch } = matches;
  const { run: runLook, stop: stopLook } = lookup;
  const busy = saving || lookup.searching;

  // `least` is 0 (no wait to show the spinner) unless someone pressed Look up.
  const look = useCallback((typed, where, least = 0) => {
    setError(null);
    setSaved(null);
    const params = new URLSearchParams({ region: where });
    if (typed) params.set('asin', typed.trim());
    const asked = { words: typed, key: params.toString(), least };
    return runLook(asked, () => api(`/admin/chapters/${itemId}?${params}`), (r) => {
      setData(r);
      setAsin(r.asin || typed || '');
      setWay(r.audible ? r.audible.suggested : 'as_is');
    }, (message) => {
      setError(message);
      setData((d) => (d ? { ...d, audible: null, problem: null } : d));
    });
  }, [itemId, runLook]);

  const pick = useCallback((m, where) => {
    setPicked(m.asin);
    look(m.asin, where);
  }, [look]);

  // typed: null to search by what Audiobookshelf has for the book, called
  // `words` in the messages. The last search's matches and chapters go at once.
  const search = useCallback((typed, where, words, least) => {
    setSearchOpen(true);
    setSearchError(null);
    setFound(null);
    setPicked(null);
    setError(null);
    setSaved(null);
    stopLook();
    setData((d) => (d ? { ...d, audible: null, problem: null } : d));
    const params = new URLSearchParams({ region: where });
    if (typed) {
      params.set('title', typed.title);
      params.set('author', typed.author);
    }
    return runSearch({ words, key: params.toString(), least }, () => api(`/admin/chapters/${itemId}/matches?${params}`), (r) => {
      setFound(r);
      if (!typed) {
        setTitle(r.search.title);
        setAuthor(r.search.author);
      }
      const best = r.matches.find((m) => m.asin === r.suggested);
      if (best) pick(best, r.search.region);
    }, setSearchError);
  }, [itemId, pick, runSearch, stopLook]);

  useEffect(() => {
    let gone = false;
    look('', 'us').then((r) => {
      if (!gone && r && !r.asin) search(null, 'us', r.book.title, 0);
    });
    if (heading.current) heading.current.focus();
    return () => { gone = true; };
  }, [look, search]);

  const submitSearch = (e) => {
    e.preventDefault();
    if (!title.trim()) {
      if (!matches.searching) setSearchError('Type the book’s title to search for it.');
      return;
    }
    const typed = { title: title.trim(), author: author.trim() };
    search(typed, region, bookWords(typed.title, typed.author));
  };

  const submitAsin = (e) => {
    e.preventDefault();
    const typed = asin.trim();
    if (!/^[A-Za-z0-9]{10}$/.test(typed)) {
      setError('An ASIN is 10 letters and numbers, like B08G9PRS1K.');
      return;
    }
    // The ASIN typed is the newest wish: a search still under way mustn't pick another.
    stopSearch();
    setPicked(null);
    look(typed, region, LEAST_MS);
  };

  const audible = data && data.audible;
  const chosen = audible && audible.ways[way];
  const newAsin = Boolean(data && data.asin && data.asin !== data.book.asin);

  const save = async () => {
    setSaving(true);
    setError(null);
    const keep = keepAsin && newAsin;
    try {
      const r = await api(`/admin/chapters/${itemId}`, {
        method: 'POST',
        body: {
          asin: data.asin, region: data.region, no_intro: way === 'no_intro', count: chosen.chapters.length, keep_asin: keep,
        },
      });
      let text = `Saved ${r.saved} chapters to Audiobookshelf. Every app shows them now.`;
      if (r.asin_saved === true) text += ` The ASIN ${data.asin} is saved on the book too.`;
      if (r.asin_saved === false) text += ' The ASIN couldn’t be saved on the book, but the chapters are.';
      setSaved(text);
      setData((d) => ({
        ...d,
        book: { ...d.book, chapters: r.saved, asin: r.asin_saved ? d.asin : d.book.asin },
        audible: null,
      }));
      if (onSaved) onSaved(r, data.asin);
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const off = chosen ? chosen.percent_off : null;
  const warn = off !== null && Math.abs(off) > audible.warn_percent;
  const other = audible && Object.keys(audible.ways).find((k) => k !== way);
  const betterOther = other && audible.suggested === other;

  return (
    <section className="card space-y-4" aria-labelledby={`find-${itemId}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 id={`find-${itemId}`} ref={heading} tabIndex={-1} className="font-medium outline-hidden">Find chapters</h3>
          <p className="text-sm text-zinc-400">
            Audible’s chapter list for this book, found through Audiobookshelf by the book’s ASIN, or by its
            title and author when it has none. Nothing changes until you press Save chapters.
          </p>
        </div>
        {onClose && <button type="button" className="btn-quiet" onClick={onClose}>Close</button>}
      </div>

      {data && (
        <p className="text-sm text-zinc-300">
          {chaptersNow(data.book)} {filesText(data.book)}, {formatClock(data.book.duration)} long.
          {data.book.asin ? ` ASIN ${data.book.asin}.` : ' No ASIN in Audiobookshelf.'}
        </p>
      )}

      <div className="space-y-1">
        <label htmlFor={`region-${itemId}`} className="block text-sm text-zinc-300">Audible store</label>
        <select id={`region-${itemId}`} className="field w-auto" value={region} onChange={(e) => setRegion(e.target.value)}>
          {REGIONS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
        </select>
      </div>

      {searchOpen ? (
        <div className="space-y-3">
          <form className="flex flex-wrap items-end gap-2" onSubmit={submitSearch} noValidate>
            <div className="w-full space-y-1 sm:w-64">
              <label htmlFor={`title-${itemId}`} className="block text-sm text-zinc-300">Title</label>
              <input id={`title-${itemId}`} className="field" value={title} maxLength={300}
                onChange={(e) => setTitle(e.target.value)} />
            </div>
            <div className="w-full space-y-1 sm:w-48">
              <label htmlFor={`author-${itemId}`} className="block text-sm text-zinc-300">Author</label>
              <input id={`author-${itemId}`} className="field" value={author} maxLength={200}
                onChange={(e) => setAuthor(e.target.value)} />
            </div>
            <SearchButton searching={matches.searching} className="btn-quiet">Search Audible</SearchButton>
          </form>
          <SearchArea search={matches} shape="matches" />
          {searchError && <p role="alert" className="text-sm text-red-400">{searchError}</p>}
          {found && found.matches.length === 0 && (
            <NothingFound words={matches.words}>
              Try a shorter title, leave the author out, try another store, or type the ASIN below.
            </NothingFound>
          )}
          {found && found.matches.length > 0 && (
            <fieldset className="space-y-2">
              <legend className="mb-2 text-sm">
                Which one is your copy? The closest in length is picked to start with.
              </legend>
              {found.matches.map((m) => {
                const length = matchLength(m, found.book.duration, found.warn_percent);
                const on = picked === m.asin;
                const who = [m.author && `by ${m.author}`, m.narrator && `read by ${m.narrator}`, m.year]
                  .filter(Boolean).join(' · ');
                return (
                  <label key={m.asin} htmlFor={`match-${itemId}-${m.asin}`}
                    className={`flex min-h-11 cursor-pointer items-start gap-3 rounded-md border p-2 ${on ? 'border-sky-500 bg-zinc-800/60' : 'border-zinc-800 hover:bg-zinc-800/40'}`}>
                    <input id={`match-${itemId}-${m.asin}`} type="radio" name={`match-${itemId}`}
                      className="mt-1 h-5 w-5 shrink-0 accent-sky-500" checked={on}
                      onChange={() => pick(m, found.search.region)} />
                    {m.cover
                      ? <img src={m.cover} alt="" loading="lazy" className="h-16 w-16 shrink-0 rounded-sm bg-zinc-800 object-cover" />
                      : <span className="h-16 w-16 shrink-0 rounded-sm bg-zinc-800" aria-hidden="true" />}
                    <span className="min-w-0 space-y-0.5 text-sm">
                      <span className="block font-medium">
                        {m.title}{m.subtitle ? `: ${m.subtitle}` : ''}{m.abridged ? ' (abridged)' : ''}
                      </span>
                      {who && <span className="block text-zinc-400">{who}</span>}
                      <span className={`block ${length.warn ? 'text-amber-400' : 'text-emerald-400'}`}>{length.text}</span>
                      <span className="block font-mono text-xs text-zinc-500">{m.asin}</span>
                    </span>
                  </label>
                );
              })}
            </fieldset>
          )}
        </div>
      ) : (
        data && (
          <button type="button" className="btn-quiet" onClick={() => search(null, region, data.book.title)}>
            Search Audible for this book
          </button>
        )
      )}

      <form className="space-y-1" onSubmit={submitAsin} noValidate>
        <label htmlFor={`asin-${itemId}`} className="block text-sm text-zinc-300">
          {searchOpen ? 'Or type the ASIN' : 'ASIN'}
        </label>
        <div className="flex flex-wrap items-end gap-2">
          <input id={`asin-${itemId}`} className="field w-40 font-mono uppercase" value={asin} maxLength={10}
            autoComplete="off" spellCheck={false} onChange={(e) => setAsin(e.target.value)} />
          <SearchButton searching={lookup.searching} className="btn-quiet" disabled={saving}>Look up</SearchButton>
        </div>
        <p className="text-xs text-zinc-500">
          It’s the 10 letters and numbers at the end of the book’s Audible address, like B08G9PRS1K.
        </p>
      </form>

      <SearchArea search={lookup} shape="lines" />
      {data && data.problem && !lookup.searching && <p role="alert" className="text-sm text-amber-400">{data.problem}</p>}

      {audible && chosen && !lookup.searching && (
        <div className="space-y-3">
          <p className="text-sm">
            Audible has {audible.found} chapters for {data.asin}
            {audible.accurate ? '.' : ', but marks this list as rough.'}
          </p>
          <p className="text-sm text-zinc-300">
            Audible’s length {formatClock(audible.length)} · this file {formatClock(data.book.duration)}
          </p>
          {audible.ways.no_intro && (
            <label htmlFor={`intro-${itemId}`} className="check">
              <input id={`intro-${itemId}`} type="checkbox" className="h-5 w-5 accent-sky-500"
                checked={way === 'no_intro'} onChange={(e) => setWay(e.target.checked ? 'no_intro' : 'as_is')} />
              <span className="text-sm">
                My copy has no “This is Audible” intro (moves every chapter {seconds(audible.intro)} earlier)
              </span>
            </label>
          )}
          {off !== null && (
            <p className={`text-sm ${warn ? 'text-amber-400' : 'text-emerald-400'}`}>
              {warn
                ? `The lengths differ by ${Math.abs(off)}%. This may be a different recording (abridged, or another narrator), so the chapters may not line up.`
                : `The lengths match (${Math.abs(off)}% apart).`}
              {betterOther && ' Changing the tick above makes them closer.'}
            </p>
          )}
          <ol className="max-h-64 overflow-y-auto rounded-sm border border-zinc-800 text-sm" aria-label="Chapters to save">
            {chosen.chapters.map((c, i) => (
              <li key={i} className="flex justify-between gap-4 border-b border-zinc-800 px-3 py-1 last:border-0">
                <span className="min-w-0 break-words">{c.title}</span>
                <span className="shrink-0 text-zinc-500">{formatClock(c.start)}</span>
              </li>
            ))}
          </ol>
          {newAsin && (
            <label htmlFor={`keep-${itemId}`} className="check">
              <input id={`keep-${itemId}`} type="checkbox" className="h-5 w-5 accent-sky-500"
                checked={keepAsin} onChange={(e) => setKeepAsin(e.target.checked)} />
              <span className="text-sm">
                Also save the ASIN {data.asin} on this book in Audiobookshelf, so next time needs no search
              </span>
            </label>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn" disabled={busy} onClick={save}>
              Save chapters
            </button>
            {onClose && <button type="button" className="btn-quiet" disabled={busy} onClick={onClose}>Cancel</button>}
          </div>
          <p className="text-xs text-zinc-500">
            Saving writes these {chosen.chapters.length} chapters to the book in Audiobookshelf, for every app
            {newAsin && keepAsin ? ', and the ASIN with them' : ''}.
          </p>
        </div>
      )}

      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {saved && <p role="status" className="text-sm text-emerald-400">{saved}</p>}
    </section>
  );
}
