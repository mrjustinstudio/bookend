import { useEffect, useId, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import { withBase } from '../base.js';
import { SaveFiles } from '../components/SaveFiles.jsx';
import { formatClock, formatDay } from '../format.js';
import { N, labels, midSentence, t, tp } from '../i18n.js';
import ConfirmDialog from '../components/Confirm.jsx';
import { Loading, Problem } from '../components/States.jsx';
import { Pill } from '../components/SettingsCards.jsx';

// Moving over from BookLore or Grimmory (MOVING-OVER.md): the person signs
// in to BookLore, sees what would come across, picks the books Bookend wasn't
// sure of, and brings it over. Bookend backs itself up first, and the move can
// be undone. Nothing in BookLore changes.

const SLOW_MS = 5 * 60_000; // a big library takes a while to read
const BOOKLORE = 'BookLore';
const GRIMMORY = 'Grimmory';
const HOW = labels({
  isbn: N('Found by its ISBN'),
  asin: N('Found by its ASIN'),
  path: N('Found by its file'),
  title: N('Found by its title and author'),
  // A comic found in Kavita by its series name and issue number.
  issue: N('Found by its series and issue number'),
});

// One change, in words.
export function changeText(c) {
  if (c.what === 'finished') return t('Marked finished');
  if (c.what === 'shelf') return t('In your collection “{name}”', { name: c.name });
  if (c.what === 'bookmark') {
    const named = c.title || c.note;
    if (named) return t('Bookmark: {name}', { name: named });
    if (c.kind === 'audio') return t('Bookmark at {time}', { time: formatClock(c.seconds) });
    // An ebook's place is a long marker, not something to read.
    return c.kind === 'ebook' ? t('Bookmark') : t('Bookmark on page {page}', { page: c.location });
  }
  if (c.kind === 'audio') {
    const time = formatClock(c.seconds);
    return c.near ? t('Place: {time} in (about)', { time }) : t('Place: {time} in', { time });
  }
  if (c.kind === 'pdf' || c.kind === 'comic') return t('Place: page {page}', { page: c.location });
  const percent = Math.round((c.fraction || 0) * 100);
  return c.near ? t('Place: {percent}% in (the book opens at the start)', { percent }) : t('Place: {percent}% in', { percent });
}

function SignIn({ onFound }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const found = await api('/move-over/booklore/look', {
        method: 'POST',
        body: { username, password },
        timeout: SLOW_MS,
      });
      setPassword('');
      onFound(found);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="card space-y-3" aria-busy={busy}>
      <h2 className="text-lg font-medium">{t('Sign in to {name}', { name: BOOKLORE })}</h2>
      <p className="text-sm text-zinc-400">
        {t('Your own {name} user name and password. Bookend uses them for this one look and doesn’t keep them.', { name: BOOKLORE })}
      </p>
      <input className="field" placeholder={t('{name} user name', { name: BOOKLORE })} aria-label={t('{name} user name', { name: BOOKLORE })}
        autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} disabled={busy} />
      <input className="field" type="password" placeholder={t('{name} password', { name: BOOKLORE })} aria-label={t('{name} password', { name: BOOKLORE })}
        autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} disabled={busy} />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <button className="btn w-full" disabled={busy || !username || !password}>
        {busy ? t('Reading your books…') : t('Look at my books')}
      </button>
      {busy && (
        <>
          <Loading shape="lines" label={t('Reading your books from {name}', { name: BOOKLORE })} />
          <p className="text-sm text-zinc-400">{t('This can take a minute for a big library.')}</p>
        </>
      )}
      <p className="text-xs text-zinc-500">
        {t('Sign in to {name} with single sign-on? Give yourself a {name} password first ({name}’s own settings), or ask whoever runs it.', { name: BOOKLORE })}
      </p>
    </form>
  );
}

function Row({ row, on, onFlip }) {
  const match = row.matches[0];
  const other = match && match.title.toLowerCase() !== row.title.toLowerCase();
  const how = HOW[row.how] || t('Found');
  return (
    <li className="flex gap-3 py-3">
      <input type="checkbox" className="mt-1" checked={on} onChange={onFlip} aria-label={t('Bring over {title}', { title: row.title })} />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="font-medium">{row.title}{row.author && <span className="font-normal text-zinc-400"> · {row.author}</span>}</p>
        <p className="text-xs text-zinc-500">
          {other ? t('{how}: “{title}” in Bookend', { how, title: match.title }) : how}
        </p>
        <ul className="text-sm">
          {row.changes.map((c, n) => <li key={n}>{changeText(c)}</li>)}
          {row.kept.map((k, n) => <li key={`k${n}`} className="text-zinc-400">{k}</li>)}
          {row.left.map((l, n) => (
            <li key={`l${n}`} className="text-zinc-400">{t('Won’t come: {what}. {why}.', { what: midSentence(l.what), why: l.why })}</li>
          ))}
        </ul>
      </div>
    </li>
  );
}

function Choose({ row, value, onPick }) {
  const name = useId();
  return (
    <li className="py-3">
      <fieldset className="space-y-1">
        <legend className="font-medium">
          {row.title}{row.author && <span className="font-normal text-zinc-400"> · {row.author}</span>}
        </legend>
        <p className="text-xs text-zinc-500">{t('Bookend isn’t sure which book this is. Pick it, or leave it out.')}</p>
        {row.matches.map((m) => (
          <label key={m.item_id} className="flex items-center gap-2 text-sm">
            <input type="radio" name={name} checked={value === m.item_id} onChange={() => onPick(m.item_id)} />
            <span>{m.title}{m.author && <span className="text-zinc-400"> · {m.author}</span>}{m.library && <span className="text-zinc-500"> ({m.library})</span>}</span>
          </label>
        ))}
        <label className="flex items-center gap-2 text-sm">
          <input type="radio" name={name} checked={!value} onChange={() => onPick(null)} />
          <span>{t('None of these')}</span>
        </label>
      </fieldset>
    </li>
  );
}

function Preview({ found, onDone, onCancel }) {
  const [skip, setSkip] = useState(() => new Set());
  const [picked, setPicked] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const flip = (key) => setSkip((s) => {
    const next = new Set(s);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    return next;
  });
  const coming = found.rows.length - found.rows.filter((r) => skip.has(r.key)).length
    + Object.values(picked).filter(Boolean).length;

  const bring = async () => {
    setBusy(true);
    setError(null);
    try {
      const run = await api('/move-over/booklore/bring', {
        method: 'POST',
        body: {
          token: found.token,
          skip: [...skip],
          picked: Object.fromEntries(Object.entries(picked).filter(([, v]) => v)),
        },
        timeout: SLOW_MS,
      });
      onDone(run);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="card space-y-2">
        <h2 className="text-lg font-medium">{t('What would come across')}</h2>
        <p className="text-sm text-zinc-400">
          {tp(found.found, '{name} has {n} book of yours.', '{name} has {n} books of yours.', { name: BOOKLORE })}{' '}
          {found.same > 0 && `${tp(found.same, '{n} is already the same in Bookend.', '{n} are already the same in Bookend.')} `}
          {found.nothing > 0 && `${tp(found.nothing, '{n} has nothing of yours to bring yet.', '{n} have nothing of yours to bring yet.')} `}
          {t('Nothing is saved until you press Bring it over.')}
        </p>
        {found.too_many > 0 && (
          <p className="text-sm text-zinc-400">
            {tp(found.too_many,
              '{n} more book was past what Bookend reads at once. They’re on the list afterwards.',
              '{n} more books were past what Bookend reads at once. They’re on the list afterwards.')}
          </p>
        )}
        {found.comics_unreachable && (
          <p className="text-sm text-amber-400" role="status">
            {t('Kavita didn’t answer, so your comics weren’t looked for in it. Try again when Kavita is back.')}
          </p>
        )}
      </div>

      {found.rows.length > 0 && (
        <section className="card" aria-labelledby="coming-title">
          <h3 id="coming-title" className="font-medium">{t('Ready to come across ({count})', { count: found.rows.length })}</h3>
          <ul className="divide-y divide-zinc-800" aria-label={t('Ready to come across')}>
            {found.rows.map((r) => <Row key={r.key} row={r} on={!skip.has(r.key)} onFlip={() => flip(r.key)} />)}
          </ul>
        </section>
      )}

      {found.choose.length > 0 && (
        <section className="card" aria-labelledby="choose-title">
          <h3 id="choose-title" className="font-medium">{t('Which book is it? ({count})', { count: found.choose.length })}</h3>
          <ul className="divide-y divide-zinc-800">
            {found.choose.map((r) => (
              <Choose key={r.key} row={r} value={picked[r.key] || null}
                onPick={(id) => setPicked((p) => ({ ...p, [r.key]: id }))} />
            ))}
          </ul>
        </section>
      )}

      {found.missing.length > 0 && (
        <details className="card">
          <summary className="cursor-pointer font-medium">{t('Not found in your Bookend library ({count})', { count: found.missing.length })}</summary>
          <p className="mt-2 text-sm text-zinc-400">{t('These stay behind. They’re on the list you can save afterwards.')}</p>
          <ul className="mt-2 space-y-1 text-sm">
            {found.missing.map((r) => <li key={r.key}>{r.title}{r.author && <span className="text-zinc-400"> · {r.author}</span>}</li>)}
          </ul>
        </details>
      )}

      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="btn" onClick={bring} disabled={busy || coming === 0}>
          {busy ? t('Bringing it over…') : t('Bring it over')}
        </button>
        <button type="button" className="btn-quiet" onClick={onCancel} disabled={busy}>{t('Cancel')}</button>
        <p className="text-sm text-zinc-400">{t('Bookend backs up its database first. You can undo it afterwards.')}</p>
      </div>
    </div>
  );
}

function Done({ run, onUndone }) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState(null);
  const [note, setNote] = useState(null);
  const s = run.summary || {};
  const undone = Boolean(run.undone_at);

  const undo = async () => {
    try {
      const r = await api(`/move-over/runs/${run.id}/undo`, { method: 'POST', timeout: SLOW_MS });
      setAsking(false);
      const kept = r.kept
        ? ` ${tp(r.kept, '{n} book you’ve read in Bookend since kept the newer place.', '{n} books you’ve read in Bookend since kept the newer place.')}`
        : '';
      if (r.undone) {
        setNote(`${t('Bookend put back what it had before.')}${kept}`);
        onUndone(r);
      } else {
        // Audiobookshelf didn't take some of it: those wait for Undo again.
        setError(`${tp(r.failed, '{n} thing couldn’t be put back. Try Undo again in a moment.', '{n} things couldn’t be put back. Try Undo again in a moment.')}${kept}`);
      }
    } catch (err) {
      setAsking(false);
      setError(err.message);
    }
  };

  let heading;
  if (run.created_at) {
    const date = formatDay(run.created_at);
    heading = undone ? t('Moved back on {date}', { date }) : t('Moved over on {date}', { date });
  } else heading = undone ? t('Moved back') : t('Moved over');

  return (
    <div className="space-y-4">
      <section className="card space-y-2" aria-labelledby="done-title">
        <div className="flex items-center gap-2">
          <h2 id="done-title" className="text-lg font-medium">{heading}</h2>
          {undone && <Pill tone="quiet">{t('Undone')}</Pill>}
        </div>
        <p className="text-sm">
          {tp(s.books || 0,
            '{n} book came across: {finished}, {places}, {shelves} into collections, {bookmarks}.',
            '{n} books came across: {finished}, {places}, {shelves} into collections, {bookmarks}.', {
              // Its own count, so each language can say "1 marked" and "2 marked" its way.
              finished: tp(s.finished || 0, '{n} marked finished', '{n} marked finished'),
              places: tp(s.places || 0, '{n} place', '{n} places'),
              shelves: s.shelves || 0,
              bookmarks: tp(s.bookmarks || 0, '{n} bookmark', '{n} bookmarks'),
            })}
        </p>
        {undone && <p className="text-sm text-zinc-400">{note || t('Bookend put back what it had before.')}</p>}
        {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        {!undone && (
          <button type="button" className="btn-quiet" onClick={() => setAsking(true)}>{t('Undo the move-over')}</button>
        )}
      </section>

      <section className="card space-y-3" aria-labelledby="left-title">
        <h3 id="left-title" className="font-medium">{t('What didn’t come across ({count})', { count: run.left.length })}</h3>
        {run.left.length === 0 ? (
          <p className="text-sm text-zinc-400">{t('Everything came across.')}</p>
        ) : (
          <>
            <SaveFiles page="/account">
              <a className="btn-quiet" href={withBase(`/api/move-over/runs/${run.id}/left.csv`)} download="bookend-move-over.csv">
                {t('Save the list (CSV)')}
              </a>
              <a className="btn-quiet" href={withBase(`/api/move-over/runs/${run.id}/left.json`)} download="bookend-move-over.json">
                {t('Save the list (JSON)')}
              </a>
            </SaveFiles>
            <ul className="divide-y divide-zinc-800 text-sm" aria-label={t('What didn’t come across')}>
              {run.left.map((l, n) => (
                <li key={n} className="py-2">
                  <p>{l.title}{l.author && <span className="text-zinc-400"> · {l.author}</span>}</p>
                  <p className="text-zinc-400">{l.what}: {l.why}.</p>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      {asking && (
        <ConfirmDialog title={t('Undo the move-over?')} action={t('Undo')} onConfirm={undo} onCancel={() => setAsking(false)}>
          {t('Bookend puts back the places and finished marks it replaced, and takes away the collections and bookmarks it added. A book you’ve read in Bookend since keeps its newer place.')}
        </ConfirmDialog>
      )}
    </div>
  );
}

export default function MoveOver({ user }) {
  const [state, setState] = useState(null);
  const [error, setError] = useState(null);
  const [found, setFound] = useState(null);
  const [run, setRun] = useState(null);
  const [again, setAgain] = useState(false);

  useEffect(() => {
    api('/move-over')
      .then((s) => {
        setState(s);
        setRun(s.last);
      })
      .catch(setError);
  }, []);

  let body;
  if (error) body = <Problem error={error} />;
  else if (!state) body = <Loading shape="lines" />;
  else if (found) {
    body = (
      <Preview found={found} onCancel={() => setFound(null)}
        onDone={(r) => { setFound(null); setRun(r); setAgain(false); }} />
    );
  } else if (run && !again) {
    body = (
      <>
        <Done run={run} onUndone={() => setRun({ ...run, undone_at: Date.now() })} />
        {state.booklore.ready && (
          <button type="button" className="btn-quiet" onClick={() => setAgain(true)}>{t('Look at {name} again', { name: BOOKLORE })}</button>
        )}
      </>
    );
  } else if (!state.booklore.ready) {
    body = (
      <div className="card space-y-2">
        <p className="text-sm text-zinc-400">{t('This isn’t turned on yet. An admin sets where {name} is, on Users.', { name: BOOKLORE })}</p>
        {user && user.is_admin && <Link to="/users" className="btn-quiet inline-block">{t('Open Users')}</Link>}
      </div>
    );
  } else body = <SignIn onFound={setFound} />;

  return (
    <div className="mx-auto w-full max-w-2xl space-y-4">
      <div>
        <h1 className="text-xl font-semibold">{t('Move over from {name}', { name: BOOKLORE })}</h1>
        <p className="text-sm text-zinc-400">
          {t('Bring your shelves, finished books, reading places and bookmarks from {name} or {other}. Bookend only reads them: nothing in {name} changes. Running it again brings only what’s new.', { name: BOOKLORE, other: GRIMMORY })}
        </p>
      </div>
      {body}
      <Link to="/account" className="text-sm text-sky-400 hover:underline">{t('Back to My account')}</Link>
    </div>
  );
}

// My account's card: shown when an admin turned the move-over on, or the
// person moved over before.
export function MoveOverCard() {
  const [state, setState] = useState(null);
  useEffect(() => {
    api('/move-over').then(setState).catch(() => setState(null));
  }, []);
  if (!state || (!state.booklore.ready && !state.last)) return null;
  const last = state.last;
  let said;
  if (!last) said = t('Bring your shelves, finished books, reading places and bookmarks from {name} or {other}.', { name: BOOKLORE, other: GRIMMORY });
  else if (last.undone_at) said = t('You moved over on {date}, then undid it.', { date: formatDay(last.created_at) });
  else said = t('You moved over on {date}.', { date: formatDay(last.created_at) });
  return (
    <section className="card space-y-2" aria-labelledby="move-over-title">
      <h2 id="move-over-title" className="text-lg font-medium">{t('Move over from {name}', { name: BOOKLORE })}</h2>
      <p className="text-sm text-zinc-400">{said}</p>
      <Link to="/account/move-over" className="btn-quiet inline-block">{last ? t('See the move-over') : t('Start')}</Link>
    </section>
  );
}

// Users' card, for admins: where BookLore is, which turns the move-over on
// for everyone.
export function MoveOverSettings() {
  const [address, setAddress] = useState('');
  const [saved, setSaved] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const id = useId();

  useEffect(() => {
    api('/admin/move-over')
      .then((r) => { setSaved(r.booklore_address); setAddress(r.booklore_address); })
      .catch((e) => setError(e.message));
  }, []);

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api('/admin/move-over', { method: 'PUT', body: { address } });
      setSaved(r.booklore_address);
      setAddress(r.booklore_address);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={save} className="card space-y-3" aria-labelledby={id}>
      <div className="flex items-center gap-2">
        <h2 id={id} className="text-lg font-medium">{t('Move over from {name}', { name: BOOKLORE })}</h2>
        {saved !== null && <Pill tone={saved ? 'good' : 'quiet'}>{saved ? t('On') : t('Off')}</Pill>}
      </div>
      <p className="text-sm text-zinc-400">
        {t('Lets everyone bring their shelves, finished books, places and bookmarks from {name} or {other}, on My account. Each person signs in to {name} with their own user name and password; Bookend only reads. Leave it empty to turn it off.', { name: BOOKLORE, other: GRIMMORY })}
      </p>
      <input className="field" placeholder="http://192.168.1.20:6060" aria-label={t('{name} address', { name: BOOKLORE })}
        value={address} onChange={(e) => setAddress(e.target.value)} disabled={saved === null} />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <button className="btn" disabled={busy || saved === null || address.trim().replace(/\/+$/, '') === saved}>{t('Save')}</button>
    </form>
  );
}
