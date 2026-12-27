import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { api } from '../api.js';
import { ago } from '../format.js';
import { KindleCard } from '../components/Kindle.jsx';

function ChangePassword() {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setDone(null);
    if (next !== again) {
      setError("The two new passwords don't match.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const r = await api('/auth/password', {
        method: 'POST',
        body: { current_password: current, new_password: next },
      });
      setCurrent('');
      setNext('');
      setAgain('');
      const n = r.signed_out_devices;
      setDone(n ? `Password changed. ${n} other device${n === 1 ? ' was' : 's were'} signed out.` : 'Password changed.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3">
      <input className="field" type="password" placeholder="Current password" aria-label="Current password"
        autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
      <input className="field" type="password" placeholder="New password (8 or more characters)" aria-label="New password"
        autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
      <input className="field" type="password" placeholder="New password again" aria-label="New password again"
        autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {done && <p className="text-sm text-emerald-400">{done}</p>}
      <button className="btn w-full" disabled={busy || !current || !next}>Change password</button>
      <p className="text-xs text-zinc-500">
        This is your Audiobookshelf password too. Your other devices are signed out when it changes.
      </p>
    </form>
  );
}

function DeleteAccount({ onDeleted }) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api('/me/delete', { method: 'POST', body: { password } });
      onDeleted();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <div className="card space-y-3">
      <h2 className="text-lg font-medium">Delete my account</h2>
      <p className="text-sm text-zinc-400">
        This deletes your account on this server, in Bookend and in Audiobookshelf, with your listening and
        reading progress, bookmarks and settings. It can’t be undone. The books stay.
      </p>
      {!open ? (
        <button type="button" className="btn-quiet text-red-400" onClick={() => setOpen(true)}>Delete my account…</button>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-3">
          <input className="field" type="password" aria-label="Your password, to confirm" placeholder="Your password, to confirm"
            autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
          <div className="flex gap-2">
            <button className="btn bg-red-700" disabled={busy || !password}>Delete it for good</button>
            <button type="button" className="btn-quiet" onClick={() => { setOpen(false); setPassword(''); setError(null); }}>
              Keep my account
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function Devices({ onSignedOut }) {
  const [devices, setDevices] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);
  const [reload, setReload] = useState(0);
  const { hash } = useLocation();

  useEffect(() => {
    api('/auth/devices')
      .then((r) => setDevices(r.devices))
      .catch((e) => setError(e.message));
  }, [reload]);

  // "Your devices" in the account menu comes straight here.
  const loaded = Boolean(devices);
  useEffect(() => {
    if (hash !== '#devices' || !loaded) return;
    const card = document.getElementById('devices');
    if (card && card.scrollIntoView) card.scrollIntoView({ block: 'start' });
  }, [hash, loaded]);

  const signOut = async (device) => {
    setBusy(device.id);
    setError(null);
    try {
      const r = await api(`/auth/devices/${device.id}/sign-out`, { method: 'POST' });
      if (r.this_device) {
        onSignedOut();
        return;
      }
      setReload((n) => n + 1);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div id="devices" className="card scroll-mt-20 space-y-3">
      <h2 className="text-lg font-medium">Your devices</h2>
      <p className="text-sm text-zinc-400">The browsers, phones and TVs signed in as you.</p>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {!devices && !error && <p className="text-sm text-zinc-400">Loading…</p>}
      {devices && (
        <ul className="divide-y divide-zinc-800" aria-label="Your devices">
          {devices.map((d) => (
            <li key={d.id} className="flex items-center gap-3 py-2">
              <div className="min-w-0 flex-1">
                <p className="truncate">{d.name || 'Web browser'}</p>
                <p className="text-xs text-zinc-500">
                  {d.this_device ? 'This device' : `Last used ${ago(d.last_used_at)}`}
                </p>
              </div>
              <button type="button" className="btn-quiet text-sm" disabled={busy === d.id}
                aria-label={`Sign out ${d.name || 'Web browser'}${d.this_device ? ' (this device)' : ''}`}
                onClick={() => signOut(d)}>
                Sign out
              </button>
            </li>
          ))}
        </ul>
      )}
      <Link to="/link-tv" className="btn-quiet inline-block">Link a TV</Link>
    </div>
  );
}

export default function Account({ user, onDeleted }) {
  return (
    <div className="mx-auto w-full max-w-2xl space-y-4">
      <AccountCard user={user} />
      <Devices onSignedOut={onDeleted} />
      <KindleCard user={user} />
      {user.type !== 'root' && <DeleteAccount onDeleted={onDeleted} />}
      <p className="text-xs text-zinc-500">
        Bookend’s version and help are in <Link to="/settings/about" className="hover:underline">Settings, About</Link>.{' '}
        <a href="/privacy" className="hover:underline">Privacy</a>
      </p>
    </div>
  );
}

function AccountCard({ user }) {
  return (
    <div className="card">
      <h2 className="mb-1 text-lg font-medium">My account</h2>
      <p className="mb-4 text-sm text-zinc-400">
        Signed in as {user.username}
        {user.is_admin ? ' (admin)' : ''}.
      </p>
      {user.type === 'guest' ? (
        <p className="text-sm text-zinc-400">Guest accounts can't change their password.</p>
      ) : (
        <ChangePassword />
      )}
    </div>
  );
}
