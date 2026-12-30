import { useCallback, useEffect, useState } from 'react';
import { api } from '../api.js';
import { withBase } from '../base.js';
import { N, dateLocale, labels, t, tp } from '../i18n.js';

// The admin Ratings page: every title's age rating, what each source says
// about it, setting it by hand, and the standards Bookend rates by.
// KINDS' and SHOWS' words are shown with t(); NAMES' come out translated.
const KINDS = [
  ['book', N('Books')],
  ['podcast', N('Podcasts')],
  ['comic', N('Comics')],
  ['music', N('Music (albums)')],
];
const SHOWS = [
  ['all', N('All')],
  ['disagree', N('Sources disagree')],
  ['unrated', N('Unrated')],
  ['by_hand', N('Set by hand')],
  ['kids', N('Kids')],
  ['teen', N('Teen')],
  ['adult', N('Adult')],
];
const NAMES = labels({ kids: N('Kids'), teen: N('Teen'), adult: N('Adult') });
const TONES = {
  kids: 'bg-emerald-500/15 text-emerald-300',
  teen: 'bg-sky-500/15 text-sky-300',
  adult: 'bg-red-500/15 text-red-300',
};
const SIZE = 50;

function when(seconds) {
  return seconds ? new Date(seconds * 1000).toLocaleString(dateLocale()) : null;
}

function Badge({ rating }) {
  return rating
    ? <span className={`rounded px-2 py-0.5 text-xs font-medium ${TONES[rating]}`}>{NAMES[rating]}</span>
    : <span className="rounded bg-zinc-800 px-2 py-0.5 text-xs text-zinc-400">{t('Unrated')}</span>;
}

// Who set a title by hand, and what the sources say instead.
function setByHand(row) {
  const vars = { name: row.set_by, rating: row.from_sources ? NAMES[row.from_sources] : '' };
  if (row.set_by) {
    return row.from_sources ? t('Set by hand by {name} (sources say {rating})', vars) : t('Set by hand by {name}', vars);
  }
  return row.from_sources ? t('Set by hand (sources say {rating})', vars) : t('Set by hand');
}

// A rating choice: Kids, Teen or Adult, or none ("" here, null to the server).
function LevelSelect({ id, label, value, onChange, none = t('No rating'), disabled }) {
  return (
    <label htmlFor={id} className="block text-sm">
      <span className="text-zinc-300">{label}</span>
      <select id={id} className="field mt-1" value={value || ''} disabled={disabled}
        onChange={(e) => onChange(e.target.value || null)}>
        <option value="">{none}</option>
        {Object.entries(NAMES).map(([v, name]) => <option key={v} value={v}>{name}</option>)}
      </select>
    </label>
  );
}

function Row({ row, picked, onPick, onSet, busy }) {
  return (
    <li className="flex gap-3 border-b border-zinc-800 py-3 last:border-0">
      <input type="checkbox" className="mt-1 h-5 w-5 shrink-0" checked={picked} onChange={onPick}
        aria-label={t('Pick {title}', { title: row.title })} />
      {row.cover
        ? <img src={withBase(row.cover)} alt="" loading="lazy" className="h-16 w-12 shrink-0 rounded-sm bg-zinc-800 object-cover" />
        : <span className="h-16 w-12 shrink-0 rounded-sm bg-zinc-800" aria-hidden="true" />}
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <span className="font-medium">{row.title}</span>
          {row.author && <span className="text-sm text-zinc-400">{row.author}</span>}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
          <Badge rating={row.rating} />
          {row.by_hand && <span>{setByHand(row)}</span>}
          {row.disagree && <span className="text-amber-400">{t('Sources disagree')}</span>}
        </div>
        {row.sources.length > 0 ? (
          <ul className="space-y-0.5 text-xs text-zinc-400">
            {row.sources.map((s) => (
              <li key={s.source}>
                <span className="text-zinc-300">{s.name}:</span> {s.said}
                {s.rating ? ` → ${NAMES[s.rating]}` : ''}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-zinc-500">{t('No source has said anything yet.')}</p>
        )}
      </div>
      <div className="w-36 shrink-0">
        <LevelSelect id={`set-${row.ref}`} label={t('Rating')} value={row.by_hand ? row.rating : null}
          none={t('From the sources')} disabled={busy} onChange={(rating) => onSet([row], rating)} />
      </div>
    </li>
  );
}

function Words({ id, label, value, onChange }) {
  return (
    <label htmlFor={id} className="block text-sm">
      <span className="text-zinc-300">{label}</span>
      <textarea id={id} className="field mt-1 min-h-28 font-mono text-xs" spellCheck={false}
        value={value.join('\n')} onChange={(e) => onChange(e.target.value.split('\n'))} />
    </label>
  );
}

// How titles are rated: an admin's to change.
function StandardsCard({ standards, onSaved }) {
  const [rules, setRules] = useState(standards.rules);
  const [unrated, setUnrated] = useState(standards.unrated);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);
  const set = (patch) => setRules({ ...rules, ...patch });
  const words = (level, list) => set({ words: { ...rules.words, [level]: list } });

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setDone(null);
    const clean = Object.fromEntries(
      Object.entries(rules.words).map(([k, list]) => [k, list.map((w) => w.trim()).filter(Boolean)]),
    );
    try {
      const out = await api('/admin/ratings/standards', {
        method: 'PUT', body: { rules: { ...rules, words: clean }, unrated },
      });
      setRules(out.rules);
      setUnrated(out.unrated);
      setDone(t('Saved. Every title is rated again by the new standards.'));
      onSaved(out);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="card">
      <summary className="min-h-11 cursor-pointer content-center font-medium">{t('Standards: how titles are rated')}</summary>
      <form className="mt-3 space-y-5" onSubmit={save}>
        <p className="text-sm text-zinc-400">
          {t('Each source’s answer is turned into Kids, Teen or Adult by these rules. The strictest answer wins, and a rating set by hand beats them all.')}
        </p>
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">{t('Unrated titles')}</legend>
          <p className="text-xs text-zinc-500">{t('Titles no source can rate. People with no highest rating always see them.')}</p>
          {[
            ['books', t('Show unrated books to people with a highest rating')],
            ['podcasts', t('Show unrated podcasts to people with a highest rating')],
            ['comics', t('Show unrated comics to people with a highest rating')],
            ['music', t('Show unrated music to people with a highest rating')],
          ].map(([area, label]) => (
            <label key={area} className="check">
              <input type="checkbox" checked={unrated[area]} onChange={(e) => setUnrated({ ...unrated, [area]: e.target.checked })} />
              {label}
            </label>
          ))}
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">
            {t('{one}, {two} and {three}', { one: 'Audiobookshelf', two: 'Google Books', three: 'Navidrome' })}
          </legend>
          <div className="grid gap-3 sm:grid-cols-2">
            <LevelSelect id="rule-explicit" label={t('A book or podcast marked explicit in {name}', { name: 'Audiobookshelf' })}
              value={rules.explicit} onChange={(v) => set({ explicit: v })} />
            <LevelSelect id="rule-google" label={t('A book {name} calls mature', { name: 'Google Books' })} value={rules.google_mature}
              onChange={(v) => set({ google_mature: v })} />
            <LevelSelect id="rule-music-explicit" label={t('Music tagged explicit')} value={rules.music_explicit}
              onChange={(v) => set({ music_explicit: v })} />
            <LevelSelect id="rule-music-clean" label={t('Music tagged clean')} value={rules.music_clean}
              onChange={(v) => set({ music_clean: v })} />
          </div>
          {!standards.google_connected && (
            <p className="text-xs text-zinc-500">
              {t('{name} is asked only once a {name} key is added under Admin, Connections.', { name: 'Google Books' })}
            </p>
          )}
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">{t('{name}’s age ratings', { name: 'Kavita' })}</legend>
          <div className="grid gap-3 sm:grid-cols-3">
            {Object.entries(standards.kavita_names).map(([n, name]) => (
              <LevelSelect key={n} id={`rule-kavita-${n}`} label={name} value={rules.kavita[n]}
                onChange={(v) => set({ kavita: { ...rules.kavita, [n]: v } })} />
            ))}
          </div>
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">{t('Words in genres, tags and subjects')}</legend>
          <p className="text-xs text-zinc-500">
            {t('One word or phrase a line. {server}’s genres and tags and {site}’s subjects are read for them; a longer phrase counts first, so “young adult” is Teen, not Adult.', { server: 'Audiobookshelf', site: 'Open Library' })}
          </p>
          <div className="grid gap-3 sm:grid-cols-3">
            <Words id="words-kids" label={NAMES.kids} value={rules.words.kids} onChange={(l) => words('kids', l)} />
            <Words id="words-teen" label={NAMES.teen} value={rules.words.teen} onChange={(l) => words('teen', l)} />
            <Words id="words-adult" label={NAMES.adult} value={rules.words.adult} onChange={(l) => words('adult', l)} />
          </div>
        </fieldset>
        {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        {done && <p role="status" className="text-sm text-emerald-400">{done}</p>}
        <button type="submit" className="btn" disabled={busy}>{t('Save the standards')}</button>
      </form>
    </details>
  );
}

// "Last looked: <when>. 120 books asked about, 3 still waiting, 40 comics rated by Kavita."
function lastLooked(last, counts) {
  const vars = {
    when: last,
    asked: tp(counts.asked || 0, '{n} book asked about', '{n} books asked about'),
    waiting: counts.waiting ? tp(counts.waiting, '{n} still waiting', '{n} still waiting') : '',
    comics: counts.comics_rated != null
      ? tp(counts.comics_rated, '{n} comic rated by {server}', '{n} comics rated by {server}', { server: 'Kavita' })
      : '',
  };
  if (vars.waiting && vars.comics) return t('Last looked: {when}. {asked}, {waiting}, {comics}.', vars);
  if (vars.waiting) return t('Last looked: {when}. {asked}, {waiting}.', vars);
  if (vars.comics) return t('Last looked: {when}. {asked}, {comics}.', vars);
  return t('Last looked: {when}. {asked}.', vars);
}

function LookUps({ standards, onStarted }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const { lookups } = standards;
  const last = when(lookups.last_run);
  const counts = lookups.last_counts || {};
  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      onStarted(await api('/admin/ratings/look-up', { method: 'POST' }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card space-y-2" aria-labelledby="ratings-lookups">
      <h2 id="ratings-lookups" className="font-medium">{t('Looking titles up')}</h2>
      <p className="text-sm text-zinc-400">
        {standards.google_connected
          ? t('Every hour {app} reads {server}’s age ratings and asks {site} and {other} about up to 120 books it hasn’t asked about lately. Only titles and ISBNs are sent.', { app: 'Bookend', server: 'Kavita', site: 'Open Library', other: 'Google Books' })
          : t('Every hour {app} reads {server}’s age ratings and asks {site} about up to 120 books it hasn’t asked about lately. Only titles and ISBNs are sent.', { app: 'Bookend', server: 'Kavita', site: 'Open Library' })}
      </p>
      <p className="text-sm" role="status">
        {lookups.running
          ? t('Looking titles up now…')
          : last
            ? lastLooked(last, counts)
            : t('Not looked up yet since {app} started.', { app: 'Bookend' })}
        {counts.no_admin_key && ` ${t('Books need the {server} admin key (Admin, Connections).', { server: 'Audiobookshelf' })}`}
      </p>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <button type="button" className="btn-quiet" disabled={busy || lookups.running} onClick={start}>{t('Look up now')}</button>
    </section>
  );
}

export default function Ratings() {
  const [standards, setStandards] = useState(null);
  const [kind, setKind] = useState('book');
  const [show, setShow] = useState('all');
  const [q, setQ] = useState('');
  const [words, setWords] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState({});
  const [bulk, setBulk] = useState('teen');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [note, setNote] = useState(null);

  useEffect(() => {
    api('/admin/ratings/standards').then(setStandards).catch((e) => setError(e.message));
  }, []);

  // Bumped to read the list again after a change.
  const [tick, setTick] = useState(0);
  const load = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    let live = true;
    const params = new URLSearchParams({ kind, show, page: String(page), size: String(SIZE) });
    if (words) params.set('q', words);
    api(`/admin/ratings?${params}`)
      .then((r) => live && setData(r))
      .catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [kind, show, words, page, tick]);

  // A search waits for a pause in typing, then shows it is looking.
  useEffect(() => {
    const timer = setTimeout(() => {
      if (q.trim() === words) return;
      setData(null);
      setPage(1);
      setWords(q.trim());
    }, 350);
    return () => clearTimeout(timer);
  }, [q, words]);

  // Another kind, filter or page: the list shows it is loading.
  const go = (change) => {
    setData(null);
    setPicked({});
    change();
  };

  const setRating = async (rows, rating) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const out = await api('/admin/ratings', {
        method: 'PUT',
        body: { kind, items: rows.map((r) => ({ ref: r.ref, title: r.title })), rating },
      });
      setNote(rating
        ? tp(out.changed, 'Set {n} title to {rating}.', 'Set {n} titles to {rating}.', { rating: NAMES[rating] })
        : tp(out.changed, 'That title goes back to what the sources say.', '{n} titles go back to what the sources say.'));
      setPicked({});
      load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const items = data?.items || [];
  const chosen = items.filter((r) => picked[r.ref]);
  const allPicked = items.length > 0 && chosen.length === items.length;

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold">{t('Ratings')}</h1>
        <p className="text-sm text-zinc-400">
          {t('Each title’s age rating (Kids, Teen or Adult), worked out from what its sources say. People with a highest rating (Admin, Users) don’t see titles above it, anywhere. Set a title by hand when the sources get it wrong.')}
        </p>
      </div>

      {standards && <LookUps standards={standards} onStarted={setStandards} />}
      {standards && <StandardsCard standards={standards} onSaved={(out) => { setStandards(out); load(); }} />}

      <section className="space-y-3" aria-labelledby="ratings-titles">
        <h2 id="ratings-titles" className="text-lg font-medium">{t('Titles')}</h2>
        <div className="flex flex-wrap gap-2" role="group" aria-label={t('Kind')}>
          {KINDS.filter(([v]) => !standards || standards.ready.includes(v)).map(([v, label]) => (
            <button key={v} type="button" aria-pressed={kind === v}
              className={`tab ${kind === v ? 'bg-zinc-800 text-zinc-100' : 'text-zinc-400 hover:bg-zinc-800'}`}
              onClick={() => go(() => { setKind(v); setPage(1); })}>
              {t(label)}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label={t('Show')}>
          {SHOWS.map(([v, label]) => (
            <button key={v} type="button" aria-pressed={show === v}
              className={`rounded-full border px-3 py-1.5 text-sm ${show === v ? 'border-sky-400 text-sky-300' : 'border-zinc-700 text-zinc-300 hover:bg-zinc-800'}`}
              onClick={() => go(() => { setShow(v); setPage(1); })}>
              {t(label)}{data?.counts ? ` (${data.counts[v]})` : ''}
            </button>
          ))}
        </div>
        <label htmlFor="ratings-search" className="sr-only">{t('Search titles')}</label>
        <input id="ratings-search" className="field max-w-md" type="search" placeholder={t('Search titles')}
          value={q} onChange={(e) => setQ(e.target.value)} />

        {note && <p role="status" className="text-sm text-emerald-400">{note}</p>}
        {error && <p role="alert" className="text-sm text-red-400">{error}</p>}

        <div className="flex flex-wrap items-end gap-3">
          <label className="check">
            <input type="checkbox" checked={allPicked} disabled={!items.length}
              onChange={(e) => setPicked(e.target.checked ? Object.fromEntries(items.map((r) => [r.ref, true])) : {})} />
            {t('Pick all on this page')}
          </label>
          <div className="w-44">
            <LevelSelect id="bulk-rating" label={tp(chosen.length, 'Set {n} picked to', 'Set {n} picked to')} value={bulk}
              none={t('From the sources')} onChange={setBulk} />
          </div>
          <button type="button" className="btn" disabled={busy || !chosen.length} onClick={() => setRating(chosen, bulk)}>
            {t('Set')}
          </button>
        </div>

        {!data ? (
          <ul className="card py-1" aria-busy="true" aria-label={t('Loading titles')}>
            {[0, 1, 2].map((n) => (
              <li key={n} className="flex animate-pulse gap-3 border-b border-zinc-800 py-3 last:border-0">
                <span className="h-16 w-12 shrink-0 rounded-sm bg-zinc-800" />
                <span className="h-4 w-1/2 rounded bg-zinc-800" />
              </li>
            ))}
          </ul>
        ) : items.length === 0 ? (
          <p className="text-sm text-zinc-400">{t('Nothing here.')}</p>
        ) : (
          <ul className="card py-1" aria-label={t('Titles')}>
            {items.map((r) => (
              <Row key={r.ref} row={r} busy={busy} picked={Boolean(picked[r.ref])}
                onPick={() => setPicked({ ...picked, [r.ref]: !picked[r.ref] })} onSet={setRating} />
            ))}
          </ul>
        )}
        {data && data.pages > 1 && (
          <div className="flex items-center gap-3 text-sm">
            <button type="button" className="btn-quiet" disabled={page <= 1} onClick={() => go(() => setPage(page - 1))}>{t('Previous')}</button>
            <span>{t('Page {page} of {pages}', { page: data.page, pages: data.pages })}</span>
            <button type="button" className="btn-quiet" disabled={page >= data.pages} onClick={() => go(() => setPage(page + 1))}>{t('Next')}</button>
          </div>
        )}
      </section>
    </div>
  );
}
