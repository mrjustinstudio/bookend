import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import ChapterFinder, { matchLength } from '../components/ChapterFinder.jsx';
import SearchArea, { bookWords, NothingFound, SearchButton, useSearching } from '../components/Searching.jsx';
import { formatDuration } from '../format.js';

const THRESHOLDS = [70, 75, 80, 85, 90, 95, 100];
// While books are being worked on, the page looks again this often.
const REFRESH_MS = 4000;

function when(seconds) {
  return seconds
    ? new Date(seconds * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
    : '';
}

function clock(seconds) {
  return new Date(seconds * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}

function Thumb({ src }) {
  return src
    ? <img src={src} alt="" loading="lazy" className="h-16 w-16 shrink-0 rounded-sm bg-zinc-800 object-cover" />
    : <span className="h-16 w-16 shrink-0 rounded-sm bg-zinc-800" aria-hidden="true" />;
}

function busyWith(status) {
  const { run, connection } = status;
  return (run.total > 0 && run.done < run.total) || connection.state === 'connecting' || Boolean(status.audible);
}

function Status({ status, onRetry, busy }) {
  const { connection, run, audible } = status;
  const dot = { listening: 'bg-emerald-400', problem: 'bg-amber-400', connecting: 'bg-sky-400' }[connection.state] || 'bg-zinc-500';
  const working = run.total > 0 && run.done < run.total;
  return (
    <section className="card space-y-3" aria-labelledby="matching-status">
      <h3 id="matching-status" className="sr-only">Status</h3>
      <p className="flex items-start gap-2 text-sm">
        <span aria-hidden="true" className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${dot}`} />
        <span>{connection.detail}</span>
      </p>
      {working && (
        <div className="space-y-1" role="status">
          <p className="text-sm text-zinc-300">{run.label}: {run.done} of {run.total} done.</p>
          <div className="h-1.5 max-w-md overflow-hidden rounded-full bg-zinc-800">
            <div className="h-full bg-sky-500" style={{ width: `${Math.round((run.done / run.total) * 100)}%` }} />
          </div>
        </div>
      )}
      {audible && (
        <p className="text-sm text-amber-400">{audible.reason} Trying again at {clock(audible.until)}.</p>
      )}
      {(connection.state === 'problem' || audible) && (
        <button type="button" className="btn-quiet" disabled={busy} onClick={onRetry}>Try again now</button>
      )}
    </section>
  );
}

function Counts({ counts }) {
  const tiles = [
    ['Matched', counts.matched],
    ['Chapters added', counts.chapters],
    ['Needs a look', counts.look],
    ['Skipped', counts.skipped],
  ];
  return (
    <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {tiles.map(([label, n]) => (
        <div key={label} className="rounded-lg border border-zinc-800 bg-zinc-900 px-4 py-3">
          <dt className="text-xs text-zinc-400">{label}</dt>
          <dd className="text-2xl font-semibold tabular-nums">{n}</dd>
        </div>
      ))}
    </dl>
  );
}

function Switches({ settings, onChange, busy }) {
  return (
    <section className="card space-y-2" aria-labelledby="matching-switches">
      <h3 id="matching-switches" className="font-medium">Switches</h3>
      <label htmlFor="auto-match" className="check">
        <input id="auto-match" type="checkbox" className="h-5 w-5 shrink-0 accent-sky-500" checked={settings.auto}
          disabled={busy} onChange={(e) => onChange({ auto: e.target.checked })} />
        <span>
          <span className="block">Match new books automatically</span>
          <span className="block text-xs text-zinc-400">Fills in only what’s empty: ASIN, description, narrators, year, series, and a cover when there’s none.</span>
        </span>
      </label>
      <label htmlFor="auto-chapters" className="check">
        <input id="auto-chapters" type="checkbox" className="h-5 w-5 shrink-0 accent-sky-500" checked={settings.chapters}
          disabled={busy} onChange={(e) => onChange({ chapters: e.target.checked })} />
        <span>
          <span className="block">Add chapters automatically</span>
          <span className="block text-xs text-zinc-400">Only to books with one chapter or none, and only when Audible’s length is within 1% of the file.</span>
        </span>
      </label>
      <div className="flex flex-wrap items-center gap-3 pt-1">
        <label htmlFor="threshold" className="text-sm">Sure enough to match without asking at</label>
        <select id="threshold" className="field w-auto" value={settings.threshold} disabled={busy}
          onChange={(e) => onChange({ threshold: Number(e.target.value) })}>
          {THRESHOLDS.map((t) => <option key={t} value={t}>{t} out of 100{t === 85 ? ' (suggested)' : ''}</option>)}
        </select>
      </div>
    </section>
  );
}

function Result({ r, duration, onUse, busy }) {
  const length = matchLength(r, duration, 1);
  const who = [r.author && `by ${r.author}`, r.narrator && `read by ${r.narrator}`, r.year].filter(Boolean).join(' · ');
  return (
    <li className="flex flex-wrap items-start gap-3 rounded-md border border-zinc-800 p-2">
      <Thumb src={r.cover} />
      <div className="min-w-0 flex-1 space-y-0.5 text-sm">
        <p className="font-medium">{r.title}{r.subtitle ? `: ${r.subtitle}` : ''}{r.abridged ? ' (abridged)' : ''}</p>
        {who && <p className="text-zinc-400">{who}</p>}
        <p className={length.warn ? 'text-amber-400' : 'text-emerald-400'}>{length.text}</p>
        <p className="text-zinc-400">
          Score {r.score} of 100 · <span className="font-mono text-xs text-zinc-500">{r.asin}</span>
        </p>
      </div>
      <button type="button" className="btn-quiet w-full sm:w-auto" disabled={busy}
        aria-label={`Use this: ${r.title} (${r.asin})`} onClick={() => onUse(r.asin)}>
        Use this
      </button>
    </li>
  );
}

function LookCard({ look, act, busy, onSaved }) {
  const book = look.book || { title: look.title, author: look.author, duration: 0 };
  const [results, setResults] = useState(look.results);
  const [asking, setAsking] = useState(look.kind === 'match' && look.results.length === 0);
  const [title, setTitle] = useState(book.title || '');
  const [author, setAuthor] = useState(book.author ? book.author.split(',')[0] : '');
  const [finding, setFinding] = useState(false);
  const [error, setError] = useState(null);
  const [nothing, setNothing] = useState(false);
  const search = useSearching();

  const submit = (e) => {
    e.preventDefault();
    if (!title.trim()) {
      setError('Type a title to search for.');
      return;
    }
    setResults([]);
    setNothing(false);
    setError(null);
    const params = new URLSearchParams({ title: title.trim(), author: author.trim() }).toString();
    const asked = { words: bookWords(title.trim(), author.trim()), key: params };
    search.run(asked, () => api(`/admin/matching/books/${look.item_id}/search?${params}`), (r) => {
      setResults(r.results);
      setNothing(r.results.length === 0);
    }, setError);
  };

  const details = [
    book.author && `by ${book.author}`,
    book.narrator && `read by ${book.narrator}`,
    book.duration ? formatDuration(book.duration) : null,
    book.asin && `ASIN ${book.asin}`,
  ].filter(Boolean).join(' · ');
  const heading = `look-${look.item_id}`;

  return (
    <li className="card space-y-3" aria-labelledby={heading}>
      <div className="flex items-start gap-3">
        <Thumb src={book.cover} />
        <div className="min-w-0 space-y-0.5">
          <h4 id={heading} className="font-medium">
            <Link to={`/book/${look.item_id}`} className="hover:text-sky-400">{book.title || look.title}</Link>
          </h4>
          {details && <p className="text-sm text-zinc-400">{details}</p>}
          <p className="text-sm text-amber-400">{look.reason}</p>
        </div>
      </div>

      {look.kind === 'match' && (
        <>
          <SearchArea search={search} shape="matches">
            {results.length > 0 && (
              <ul className="space-y-2" aria-label={`Audible’s closest for ${book.title}`}>
                {results.map((r) => (
                  <Result key={r.asin} r={r} duration={book.duration}
                    busy={busy} onUse={(asin) => act(`/admin/matching/books/${look.item_id}/use`, { asin })} />
                ))}
              </ul>
            )}
            {nothing && (
              <NothingFound words={search.words}>Try a shorter title, or leave the author out.</NothingFound>
            )}
          </SearchArea>
          {asking ? (
            <form className="flex flex-wrap items-end gap-2" onSubmit={submit} noValidate>
              <div className="w-full space-y-1 sm:w-64">
                <label htmlFor={`title-${look.item_id}`} className="block text-sm text-zinc-300">Title</label>
                <input id={`title-${look.item_id}`} className="field" value={title} maxLength={300}
                  onChange={(e) => setTitle(e.target.value)} />
              </div>
              <div className="w-full space-y-1 sm:w-48">
                <label htmlFor={`author-${look.item_id}`} className="block text-sm text-zinc-300">Author</label>
                <input id={`author-${look.item_id}`} className="field" value={author} maxLength={200}
                  onChange={(e) => setAuthor(e.target.value)} />
              </div>
              <SearchButton searching={search.searching} className="btn-quiet">Search Audible</SearchButton>
            </form>
          ) : (
            <button type="button" className="btn-quiet" onClick={() => setAsking(true)}>Search with other words</button>
          )}
        </>
      )}

      {look.kind === 'chapters' && look.chapters && look.chapters.found && (
        <p className="text-sm text-zinc-300">
          Audible has {look.chapters.found} chapters for {look.chapters.asin}
          {look.chapters.length ? `, ${formatDuration(look.chapters.length)} long` : ''}.
        </p>
      )}
      {look.kind === 'chapters' && (
        finding
          ? <ChapterFinder itemId={look.item_id} onSaved={onSaved} onClose={() => setFinding(false)} />
          : <button type="button" className="btn-quiet" onClick={() => setFinding(true)}>Find chapters</button>
      )}

      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <div>
        <button type="button" className="btn-quiet" disabled={busy}
          onClick={() => act(`/admin/matching/books/${look.item_id}/skip`)}>
          {look.kind === 'match' ? 'None of these' : 'Skip this book'}
        </button>
      </div>
    </li>
  );
}

function Change({ c, act, busy }) {
  const [asking, setAsking] = useState(false);
  const label = c.kind === 'match' ? 'Matched' : 'Chapters';
  return (
    <li className="space-y-1 border-b border-zinc-800 py-3 last:border-b-0">
      <p className="text-sm">
        <span className="mr-2 rounded-sm bg-zinc-800 px-1.5 py-0.5 text-xs text-zinc-300">{label}</span>
        <Link to={`/book/${c.item_id}`} className="font-medium hover:text-sky-400">{c.title}</Link>
      </p>
      <p className={`text-sm ${c.undone_at ? 'text-zinc-500 line-through' : 'text-zinc-300'}`}>{c.summary}</p>
      <p className="text-xs text-zinc-500">
        {c.by ? `By ${c.by}` : 'Automatic'} · {when(c.at)}
        {c.score != null && ` · score ${c.score}`}
        {c.undone_at && ` · undone by ${c.undone_by} ${when(c.undone_at)}`}
      </p>
      {!c.undone_at && (
        asking ? (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <span className="text-sm text-zinc-300">
              {c.kind === 'match'
                ? 'Put back what matching filled in (and take away a cover it added)?'
                : 'Put back the chapters the book had before?'}
            </span>
            <button type="button" className="btn-quiet" disabled={busy}
              onClick={async () => { await act(`/admin/matching/changes/${c.id}/undo`); setAsking(false); }}>
              Yes, undo
            </button>
            <button type="button" className="btn-quiet" onClick={() => setAsking(false)}>Keep it</button>
          </div>
        ) : (
          <button type="button" className="btn-quiet" aria-label={`Undo: ${label.toLowerCase()} ${c.title}`}
            onClick={() => setAsking(true)}>
            Undo
          </button>
        )
      )}
    </li>
  );
}

// Admins: automatic matching. New audiobooks are found on Audible as
// Audiobookshelf adds them, then given chapters; what isn't clear waits here.
export default function Matching() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  const timer = useRef(null);

  const load = useCallback(() => api('/admin/matching').then(setData).catch((e) => setError(e.message)), []);

  useEffect(() => {
    load();
  }, [load]);

  // Look again while books are being worked on; not when nothing is.
  useEffect(() => {
    if (!data || !busyWith(data.status)) return undefined;
    timer.current = setTimeout(load, REFRESH_MS);
    return () => clearTimeout(timer.current);
  }, [data, load]);

  const act = async (path, body, method = 'POST') => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const r = await api(path, { method, body });
      if (r && r.counts) setData(r);
      else await load();
      if (r && r.message) setNote(r.message);
      if (r && typeof r.queued === 'number') {
        setNote(r.queued ? `${r.queued} book${r.queued === 1 ? ' is' : 's are'} in the queue.` : 'Every audiobook is matched and has chapters.');
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (!data) {
    return error ? <p role="alert" className="text-sm text-red-400">{error}</p> : <p className="text-sm text-zinc-400">Loading…</p>;
  }

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6">
      <div>
        <h2 className="text-xl font-semibold">Matching</h2>
        <p className="text-sm text-zinc-400">
          As Audiobookshelf adds an audiobook, Bookend finds it on Audible and fills in what’s missing, then adds
          its chapters. Only empty fields are filled, and every change can be undone. A book Bookend isn’t sure about
          waits below for you.
        </p>
      </div>

      <Status status={data.status} busy={busy} onRetry={() => act('/admin/matching/retry')} />
      <Counts counts={data.counts} />
      {note && <p role="status" className="text-sm text-emerald-400">{note}</p>}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <Switches settings={data.settings} busy={busy}
        onChange={(change) => act('/admin/matching/settings', change, 'PUT')} />

      <section className="space-y-2" aria-labelledby="match-everything">
        <h3 id="match-everything" className="sr-only">Match everything</h3>
        <button type="button" className="btn" disabled={busy} onClick={() => act('/admin/matching/run')}>
          Match everything now
        </button>
        <p className="text-xs text-zinc-500">
          Looks again at every audiobook with no ASIN or no chapters, including the ones below. Skipped books are left alone.
        </p>
      </section>

      <section className="space-y-3" aria-labelledby="needs-a-look">
        <h3 id="needs-a-look" className="text-lg font-medium">Needs a look ({data.counts.look})</h3>
        {data.look.length === 0
          ? <p className="text-sm text-zinc-400">Nothing waiting.</p>
          : (
            <ul className="space-y-3">
              {data.look.map((l) => (
                <LookCard key={`${l.item_id}-${l.updated_at}`} look={l} act={act} busy={busy} onSaved={load} />
              ))}
            </ul>
          )}
      </section>

      <section className="space-y-1" aria-labelledby="history">
        <h3 id="history" className="text-lg font-medium">History</h3>
        {data.history.length === 0
          ? <p className="text-sm text-zinc-400">No changes yet.</p>
          : <ul className="card py-1">{data.history.map((c) => <Change key={c.id} c={c} act={act} busy={busy} />)}</ul>}
      </section>

      {data.skipped.length > 0 && (
        <details className="card">
          <summary className="min-h-11 cursor-pointer content-center font-medium">Skipped ({data.counts.skipped})</summary>
          <p className="mt-1 text-sm text-zinc-400">Matching leaves these alone. Look again lets it try them next time.</p>
          <ul className="mt-2">
            {data.skipped.map((s) => (
              <li key={s.item_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 py-2 last:border-b-0">
                <span className="min-w-0 text-sm">
                  <Link to={`/book/${s.item_id}`} className="hover:text-sky-400">{s.title}</Link>
                  {s.skipped_by && <span className="text-zinc-500"> · skipped by {s.skipped_by}</span>}
                </span>
                <button type="button" className="btn-quiet" disabled={busy}
                  onClick={() => act(`/admin/matching/books/${s.item_id}/skip`, undefined, 'DELETE')}>
                  Look again
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
