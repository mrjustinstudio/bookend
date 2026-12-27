import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';

const KINDS = [
  ['user', 'Regular'],
  ['guest', 'Guest (can’t change their own password)'],
  ['admin', 'Admin'],
];
const KIND_NAMES = { root: 'Root', admin: 'Admin', user: 'Regular', guest: 'Guest' };

function seen(ms) {
  return ms ? `Last seen ${new Date(ms).toLocaleDateString()}` : 'Not seen yet';
}

// The choices shared by "Add someone" and changing someone.
function Choices({ value, onChange, libraries, lockKind }) {
  const set = (patch) => onChange({ ...value, ...patch });
  const all = value.libraries === null;
  const toggle = (id) => {
    const now = value.libraries || [];
    set({ libraries: now.includes(id) ? now.filter((x) => x !== id) : [...now, id] });
  };
  return (
    <>
      {!lockKind && (
        <label className="block text-sm">
          <span className="text-zinc-300">Kind of account</span>
          <select className="field mt-1" value={value.type} onChange={(e) => set({ type: e.target.value })}>
            {KINDS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select>
        </label>
      )}
      <label className="check">
        <input type="checkbox" checked={value.can_download} onChange={(e) => set({ can_download: e.target.checked })} />
        Can save books to their phone
      </label>
      <label className="check">
        <input type="checkbox" checked={value.comics} onChange={(e) => set({ comics: e.target.checked })} />
        Can read comics
      </label>
      <fieldset className="space-y-1 text-sm">
        <legend className="mb-1 text-zinc-300">Libraries</legend>
        <label className="check">
          <input type="checkbox" checked={all} onChange={(e) => set({ libraries: e.target.checked ? null : [] })} />
          All libraries
        </label>
        {!all && libraries.map((lib) => (
          <label key={lib.id} className="check pl-6">
            <input type="checkbox" checked={value.libraries.includes(lib.id)} onChange={() => toggle(lib.id)} />
            {lib.name}
          </label>
        ))}
        {!all && value.libraries.length === 0 && (
          <p className="pl-5 text-xs text-amber-400">With no library ticked, they won’t see any books.</p>
        )}
      </fieldset>
    </>
  );
}

const FRESH = { username: '', password: '', type: 'user', can_download: false, comics: false, libraries: null };

function AddSomeone({ libraries, onAdded }) {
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
      setDone(`Added ${person.username}. They can sign in now.`);
      onAdded(person);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="card space-y-3">
      <h3 className="font-medium">Add someone</h3>
      <input className="field" aria-label="User name" placeholder="User name" autoComplete="off"
        value={value.username} onChange={(e) => setValue({ ...value, username: e.target.value })} />
      <input className="field" type="password" aria-label="Password" placeholder="Password (8 or more characters)"
        autoComplete="new-password" value={value.password} onChange={(e) => setValue({ ...value, password: e.target.value })} />
      <Choices value={value} onChange={setValue} libraries={libraries} />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {done && <p role="status" className="text-sm text-emerald-400">{done}</p>}
      <button className="btn w-full" disabled={busy || !value.username.trim() || !value.password}>Add</button>
      <p className="text-xs text-zinc-500">This makes an Audiobookshelf account, so they can use Audiobookshelf’s own apps too.</p>
    </form>
  );
}

function Person({ person, me, libraries, onChanged, onRemoved }) {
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
    setValue({ type: person.type, can_download: person.can_download, comics: person.comics, libraries: person.libraries });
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
    const body = { can_download: value.can_download, comics: value.comics, libraries: value.libraries };
    if (!isMe && !isRoot) body.type = value.type;
    if (password) body.password = password;
    run(async () => {
      onChanged(await api(`/admin/users/${person.id}`, { method: 'PATCH', body }));
      setPassword('');
    }, password ? 'Saved. Their new password works now, and they were signed out.' : 'Saved.');
  };

  const turn = (active) =>
    run(async () => {
      onChanged(await api(`/admin/users/${person.id}`, { method: 'PATCH', body: { is_active: active } }));
    }, active ? 'Turned back on.' : 'Turned off. They can’t sign in until it’s turned back on.');

  const remove = () =>
    run(async () => {
      await api(`/admin/users/${person.id}`, { method: 'DELETE' });
      onRemoved(person.id);
    }, 'Removed.');

  return (
    <li className="card space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-medium">{person.username}</span>
        <span className="text-sm text-zinc-400">{KIND_NAMES[person.type] || person.type}</span>
        {isMe && <span className="text-sm text-zinc-400">(you)</span>}
        {!person.is_active && <span className="text-sm text-amber-400">Turned off</span>}
        <span className="ml-auto text-xs text-zinc-500">
          {person.uses_bookend ? 'Uses Bookend · ' : ''}{seen(person.last_seen)}
        </span>
      </div>
      <p className="text-xs text-zinc-400">
        {person.libraries === null ? 'All libraries' : `${person.libraries.length} of ${libraries.length} libraries`}
        {person.can_download ? ' · Can save to phone' : ''}
        {person.comics ? ' · Comics' : ''}
      </p>
      {isRoot && !isMe ? (
        <p className="text-xs text-zinc-500">The root account can only be changed in Audiobookshelf.</p>
      ) : !open ? (
        <button type="button" className="btn-quiet" onClick={start}>Change</button>
      ) : (
        <form onSubmit={save} noValidate className="space-y-3 border-t border-zinc-800 pt-3">
          <Choices value={value} onChange={setValue} libraries={libraries} lockKind={isMe || isRoot} />
          {!isMe && (
            <input className="field" type="password" aria-label={`New password for ${person.username}`}
              placeholder="New password (leave empty to keep theirs)" autoComplete="new-password"
              value={password} onChange={(e) => setPassword(e.target.value)} />
          )}
          <div className="flex flex-wrap gap-2">
            <button className="btn" disabled={busy}>Save</button>
            <button type="button" className="btn-quiet" onClick={() => setOpen(false)}>Close</button>
            {!isMe && (
              <button type="button" className="btn-quiet" disabled={busy} onClick={() => turn(!person.is_active)}>
                {person.is_active ? 'Turn off' : 'Turn on'}
              </button>
            )}
            {!isMe && !confirming && (
              <button type="button" className="btn-quiet text-red-400" onClick={() => setConfirming(true)}>Remove</button>
            )}
          </div>
          {confirming && (
            <div role="alertdialog" aria-label={`Remove ${person.username}?`} className="rounded-sm border border-red-900 p-3 text-sm">
              <p>
                Remove {person.username}? This deletes their Audiobookshelf account with all their progress and
                bookmarks. It can’t be undone. (Turning them off keeps everything.)
              </p>
              <div className="mt-2 flex gap-2">
                <button type="button" className="btn bg-red-700" disabled={busy} onClick={remove}>Yes, remove</button>
                <button type="button" className="btn-quiet" onClick={() => setConfirming(false)}>Keep them</button>
              </div>
            </div>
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

  if (error) {
    return (
      <div className="card max-w-4xl space-y-2">
        <p role="alert" className="text-sm text-red-400">{error.message}</p>
        {error.status === 503 && <Link className="text-sm text-sky-400 hover:underline" to="/settings/connections">Open Connections</Link>}
      </div>
    );
  }
  if (!data) return <p className="text-sm text-zinc-400">Loading…</p>;

  const replace = (person) => setData((d) => ({ ...d, users: d.users.map((p) => (p.id === person.id ? person : p)) }));
  return (
    <div className="max-w-4xl space-y-4">
      <p className="text-sm text-zinc-400">
        Everyone here signs in with their Audiobookshelf user name and password.
      </p>
      <ul className="space-y-2">
        {data.users.map((p) => (
          <Person key={p.id} person={p} me={user.abs_user_id} libraries={data.libraries} onChanged={replace}
            onRemoved={(id) => setData((d) => ({ ...d, users: d.users.filter((x) => x.id !== id) }))} />
        ))}
      </ul>
      <AddSomeone libraries={data.libraries}
        onAdded={(person) => setData((d) => ({ ...d, users: [...d.users, person] }))} />
    </div>
  );
}
