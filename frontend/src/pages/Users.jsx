import { useEffect, useId, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import { N, dateLocale, labels, t } from '../i18n.js';
import { Loading, NotSetUp, Problem } from '../components/States.jsx';
import ConfirmDialog from '../components/Confirm.jsx';
import { MoveOverSettings } from './MoveOver.jsx';

const KINDS = [
  ['user', N('Regular')],
  ['guest', N('Guest (can’t change their own password)')],
  ['admin', N('Admin')],
];
const KIND_NAMES = labels({ root: N('Root'), admin: N('Admin'), user: N('Regular'), guest: N('Guest') });
// What someone sees, and when each one shows (the app it needs connected).
// The app's name (last) fills in the {name} of the words before it.
const SEES = [
  ['audiobooks', N('Audiobooks')],
  ['ebooks', N('Ebooks')],
  ['podcasts', N('Podcasts'), N('shows once {name} has a podcast library'), 'Audiobookshelf'],
  ['comics', N('Comics'), N('shows once {name} is connected'), 'Kavita'],
  ['music', N('Music'), N('shows once {name} is connected'), 'Navidrome'],
];
const DEFAULT_KINDS = ['audiobooks', 'ebooks', 'podcasts'];
// A default kind someone doesn't see, as a whole phrase.
const NONE_OF = labels({ audiobooks: N('No audiobooks'), ebooks: N('No ebooks'), podcasts: N('No podcasts') });
// The highest age rating someone sees (Settings, Ratings sets what each title is).
const RATINGS = [
  ['adult', N('Adult (no limit)')],
  ['teen', N('Teen: Kids and Teen titles')],
  ['kids', N('Kids: Kids titles only')],
];
const UP_TO = labels({ kids: N('Up to Kids'), teen: N('Up to Teen') });

// "· Comics · No ebooks · Up to Teen": what differs from audiobooks and
// ebooks with no age limit.
function seesText(kinds = DEFAULT_KINDS, rating = 'adult') {
  return SEES.map(([key, label]) => {
    const on = kinds.includes(key);
    if (DEFAULT_KINDS.includes(key)) return on ? '' : ` · ${NONE_OF[key]}`;
    return on ? ` · ${t(label)}` : '';
  }).join('') + (UP_TO[rating] ? ` · ${UP_TO[rating]}` : '');
}

function seen(ms) {
  return ms ? t('Last seen {date}', { date: new Date(ms).toLocaleDateString(dateLocale()) }) : t('Not seen yet');
}

// The choices shared by "Add someone" and changing someone.
function Choices({ value, onChange, libraries, lockKind, connected }) {
  const set = (patch) => onChange({ ...value, ...patch });
  const kinds = value.kinds || DEFAULT_KINDS;
  const flip = (key) => {
    const next = kinds.includes(key) ? kinds.filter((k) => k !== key) : [...kinds, key];
    set({ kinds: SEES.map(([k]) => k).filter((k) => next.includes(k)) });
  };
  const ratingId = useId();
  const all = value.libraries === null;
  const toggle = (id) => {
    const now = value.libraries || [];
    set({ libraries: now.includes(id) ? now.filter((x) => x !== id) : [...now, id] });
  };
  return (
    <>
      {!lockKind && (
        <label className="block text-sm">
          <span className="text-zinc-300">{t('Kind of account')}</span>
          <select className="field mt-1" value={value.type} onChange={(e) => set({ type: e.target.value })}>
            {KINDS.map(([v, label]) => <option key={v} value={v}>{t(label)}</option>)}
          </select>
        </label>
      )}
      <label className="check">
        <input type="checkbox" checked={value.can_download} onChange={(e) => set({ can_download: e.target.checked })} />
        {t('Can save books to their phone')}
      </label>
      <fieldset className="space-y-1 text-sm">
        <legend className="mb-1 text-zinc-300">{t('What they see')}</legend>
        {SEES.map(([key, label, app, appName]) => (
          <label key={key} className="check">
            <input type="checkbox" checked={kinds.includes(key)} onChange={() => flip(key)} />
            {t(label)}
            {app && connected && !connected.includes(key) && (
              <span className="text-xs text-zinc-500">({t(app, { name: appName })})</span>
            )}
          </label>
        ))}
        {kinds.length === 0 && (
          <p className="pl-5 text-xs text-amber-400">{t('With nothing ticked, they won’t see anything.')}</p>
        )}
      </fieldset>
      <div className="text-sm">
        <label htmlFor={ratingId} className="text-zinc-300">{t('Highest age rating')}</label>
        <select id={ratingId} className="field mt-1" value={value.max_rating || 'adult'}
          aria-describedby={`${ratingId}-help`} onChange={(e) => set({ max_rating: e.target.value })}>
          {RATINGS.map(([v, label]) => <option key={v} value={v}>{t(label)}</option>)}
        </select>
        <p id={`${ratingId}-help`} className="mt-1 text-xs text-zinc-500">
          {t('Titles above it are hidden from them everywhere. Admin, Ratings shows each title’s rating.')}
        </p>
      </div>
      <fieldset className="space-y-1 text-sm">
        <legend className="mb-1 text-zinc-300">{t('Libraries')}</legend>
        <label className="check">
          <input type="checkbox" checked={all} onChange={(e) => set({ libraries: e.target.checked ? null : [] })} />
          {t('All libraries')}
        </label>
        {!all && libraries.map((lib) => (
          <label key={lib.id} className="check pl-6">
            <input type="checkbox" checked={value.libraries.includes(lib.id)} onChange={() => toggle(lib.id)} />
            {lib.name}
          </label>
        ))}
        {!all && value.libraries.length === 0 && (
          <p className="pl-5 text-xs text-amber-400">{t('With no library ticked, they won’t see any books.')}</p>
        )}
      </fieldset>
    </>
  );
}

const FRESH = {
  username: '', password: '', type: 'user', can_download: false, kinds: DEFAULT_KINDS, max_rating: 'adult', libraries: null,
};

function AddSomeone({ libraries, connected, onAdded }) {
  const [value, setValue] = useState(FRESH);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const person = await api('/admin/users', { method: 'POST', body: { ...value, username: value.username.trim() } });
      setValue(FRESH);
      setDone(t('Added {name}. They can sign in now.', { name: person.username }));
      onAdded(person);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="card space-y-3">
      <h2 className="font-medium">{t('Add someone')}</h2>
      <input className="field" aria-label={t('User name')} placeholder={t('User name')} autoComplete="off"
        value={value.username} onChange={(e) => setValue({ ...value, username: e.target.value })} />
      <input className="field" type="password" aria-label={t('Password')} placeholder={t('Password (8 or more characters)')}
        autoComplete="new-password" value={value.password} onChange={(e) => setValue({ ...value, password: e.target.value })} />
      <Choices value={value} onChange={setValue} libraries={libraries} connected={connected} />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {done && <p role="status" className="text-sm text-emerald-400">{done}</p>}
      <button className="btn w-full" disabled={busy || !value.username.trim() || !value.password}>{t('Add')}</button>
      <p className="text-xs text-zinc-500">{t('This makes an {name} account, so they can use {name}’s own apps too.', { name: 'Audiobookshelf' })}</p>
    </form>
  );
}

function Person({ person, me, libraries, connected, onChanged, onRemoved }) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(null);
  const [password, setPassword] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);
  const isMe = person.id === me;
  const isRoot = person.type === 'root';

  const start = () => {
    setValue({
      type: person.type, can_download: person.can_download, kinds: person.kinds,
      max_rating: person.max_rating || 'adult', libraries: person.libraries,
    });
    setPassword('');
    setError(null);
    setDone(null);
    setOpen(true);
  };

  const run = async (work, message) => {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await work();
      setDone(message);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const save = (e) => {
    e.preventDefault();
    const body = {
      can_download: value.can_download, kinds: value.kinds, max_rating: value.max_rating, libraries: value.libraries,
    };
    if (!isMe && !isRoot) body.type = value.type;
    if (password) body.password = password;
    run(async () => {
      onChanged(await api(`/admin/users/${person.id}`, { method: 'PATCH', body }));
      setPassword('');
    }, password ? t('Saved. Their new password works now, and they were signed out.') : t('Saved.'));
  };

  const turn = (active) =>
    run(async () => {
      onChanged(await api(`/admin/users/${person.id}`, { method: 'PATCH', body: { is_active: active } }));
    }, active ? t('Turned back on.') : t('Turned off. They can’t sign in until it’s turned back on.'));

  const remove = () =>
    run(async () => {
      await api(`/admin/users/${person.id}`, { method: 'DELETE' });
      onRemoved(person.id);
    }, t('Removed.'));

  return (
    <li className="card space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-medium">{person.username}</span>
        <span className="text-sm text-zinc-400">{KIND_NAMES[person.type] || person.type}</span>
        {isMe && <span className="text-sm text-zinc-400">{t('(you)')}</span>}
        {!person.is_active && <span className="text-sm text-amber-400">{t('Turned off')}</span>}
        <span className="ml-auto text-xs text-zinc-500">
          {person.uses_bookend ? `${t('Uses Bookend')} · ` : ''}{seen(person.last_seen)}
        </span>
      </div>
      <p className="text-xs text-zinc-400">
        {person.libraries === null
          ? t('All libraries')
          : t('{count} of {total} libraries', { count: person.libraries.length, total: libraries.length })}
        {person.can_download ? ` · ${t('Can save to phone')}` : ''}
        {seesText(person.kinds, person.max_rating)}
      </p>
      {isRoot && !isMe ? (
        <p className="text-xs text-zinc-500">{t('The root account can only be changed in {name}.', { name: 'Audiobookshelf' })}</p>
      ) : !open ? (
        <button type="button" className="btn-quiet" onClick={start}>{t('Change')}</button>
      ) : (
        <form onSubmit={save} noValidate className="space-y-3 border-t border-zinc-800 pt-3">
          <Choices value={value} onChange={setValue} libraries={libraries} lockKind={isMe || isRoot}
            connected={connected} />
          {!isMe && (
            <input className="field" type="password" aria-label={t('New password for {name}', { name: person.username })}
              placeholder={t('New password (leave empty to keep theirs)')} autoComplete="new-password"
              value={password} onChange={(e) => setPassword(e.target.value)} />
          )}
          <div className="flex flex-wrap gap-2">
            <button className="btn" disabled={busy}>{t('Save')}</button>
            <button type="button" className="btn-quiet" onClick={() => setOpen(false)}>{t('Close')}</button>
            {!isMe && (
              <button type="button" className="btn-quiet" disabled={busy} onClick={() => turn(!person.is_active)}>
                {person.is_active ? t('Turn off') : t('Turn on')}
              </button>
            )}
            {!isMe && !confirming && (
              <button type="button" className="btn-quiet text-red-400" onClick={() => setConfirming(true)}>{t('Remove')}</button>
            )}
          </div>
          {confirming && (
            <ConfirmDialog title={t('Remove {name}?', { name: person.username })} action={t('Remove')} busy={busy}
              onConfirm={() => remove().finally(() => setConfirming(false))}
              onCancel={() => setConfirming(false)}>
              {t('This deletes their {name} account with all their progress and bookmarks. It can’t be undone. (Turning them off keeps everything.)', { name: 'Audiobookshelf' })}
            </ConfirmDialog>
          )}
        </form>
      )}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {done && <p role="status" className="text-sm text-emerald-400">{done}</p>}
    </li>
  );
}

export default function Users({ user }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/admin/users').then(setData).catch((e) => setError(e));
  }, []);

  if (error && error.status === 503) {
    return (
      <div className="max-w-4xl">
        <NotSetUp level={2} title={t('Users: not set up')} to="/connections" button={t('Open Connections')}>
          {error.message}
        </NotSetUp>
      </div>
    );
  }
  if (error) return <Problem error={error} />;
  if (!data) return <Loading shape="cards" />;

  const replace = (person) => setData((d) => ({ ...d, users: d.users.map((p) => (p.id === person.id ? person : p)) }));
  return (
    <div className="max-w-4xl space-y-4">
      <p className="text-sm text-zinc-400">
        {t('Everyone here signs in with their {name} user name and password.', { name: 'Audiobookshelf' })}
      </p>
      <ul className="space-y-2">
        {data.users.map((p) => (
          <Person key={p.id} person={p} me={user.abs_user_id} libraries={data.libraries} connected={data.connected}
            onChanged={replace}
            onRemoved={(id) => setData((d) => ({ ...d, users: d.users.filter((x) => x.id !== id) }))} />
        ))}
      </ul>
      <AddSomeone libraries={data.libraries} connected={data.connected}
        onAdded={(person) => setData((d) => ({ ...d, users: [...d.users, person] }))} />
      <MoveOverSettings />
    </div>
  );
}
