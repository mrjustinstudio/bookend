import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { api } from '../api.js';
import { withBase } from '../base.js';
import { ago } from '../format.js';
import { t, tp } from '../i18n.js';
import { KindleCard } from '../components/Kindle.jsx';
import { MoveOverCard } from './MoveOver.jsx';
import { Loading, Problem } from '../components/States.jsx';
import { SavedList } from '../components/SettingsCards.jsx';
import { HelpRows } from './Status.jsx';
import { SaveFiles } from '../components/SaveFiles.jsx';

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
      setError(t("The two new passwords don't match."));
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
      setDone(n
        ? tp(n, 'Password changed. {n} other device was signed out.', 'Password changed. {n} other devices were signed out.')
        : t('Password changed.'));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3">
      <input className="field" type="password" placeholder={t('Current password')} aria-label={t('Current password')}
        autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
      <input className="field" type="password" placeholder={t('New password (8 or more characters)')} aria-label={t('New password')}
        autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
      <input className="field" type="password" placeholder={t('New password again')} aria-label={t('New password again')}
        autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {done && <p className="text-sm text-emerald-400">{done}</p>}
      <button className="btn w-full" disabled={busy || !current || !next}>{t('Change password')}</button>
      <p className="text-xs text-zinc-500">
        {t('This is your {name} password too. Your other devices are signed out when it changes.', { name: 'Audiobookshelf' })}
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
      <h2 className="text-lg font-medium">{t('Delete my account')}</h2>
      <p className="text-sm text-zinc-400">
        {t('This deletes your account on this server, in Bookend and in {name}, with your listening and reading progress, bookmarks and settings. It can’t be undone. The books stay.', { name: 'Audiobookshelf' })}
      </p>
      {!open ? (
        <button type="button" className="btn-quiet text-red-400" onClick={() => setOpen(true)}>{t('Delete my account…')}</button>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-3">
          <input className="field" type="password" aria-label={t('Your password, to confirm')} placeholder={t('Your password, to confirm')}
            autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
          <div className="flex gap-2">
            <button className="btn btn-danger" disabled={busy || !password}>{t('Delete it for good')}</button>
            <button type="button" className="btn-quiet" onClick={() => { setOpen(false); setPassword(''); setError(null); }}>
              {t('Keep my account')}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

// My account > Your data (STUDIO-GAPS gap 8): everything Bookend keeps about
// this person, to keep or to take elsewhere, and where the privacy policy is.
function YourData() {
  const day = new Date().toISOString().slice(0, 10);
  return (
    <section aria-labelledby="your-data-title" className="card space-y-3">
      <h2 id="your-data-title" className="text-lg font-medium">{t('Your data')}</h2>
      <p className="text-sm text-zinc-400">
        {t('Download everything Bookend keeps about you: your account, settings, places, bookmarks, collections, the devices you’re signed in on and the problems you reported. Passwords and sign-in keys are never in it.')}
      </p>
      <SaveFiles page="/account">
        <a className="btn-quiet" href={withBase('/api/me/export')} download={`bookend-my-data-${day}.json`}>{t('Download (JSON)')}</a>
        <a className="btn-quiet" href={withBase('/api/me/export.zip')} download={`bookend-my-data-${day}.zip`}>{t('Download (CSV files, zipped)')}</a>
      </SaveFiles>
      <p className="text-sm text-zinc-400">
        {t('What Bookend keeps, and why, is in the {page}.', {
          page: <a href={withBase('/privacy')} className="text-sky-400 underline underline-offset-2">{t('privacy policy')}</a>,
        })}
      </p>
    </section>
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
      <h2 className="text-lg font-medium">{t('Your devices')}</h2>
      <p className="text-sm text-zinc-400">{t('The browsers, phones and TVs signed in as you.')}</p>
      {error && <Problem error={error} />}
      {!devices && !error && <Loading shape="lines" />}
      {devices && (
        <ul className="divide-y divide-zinc-800" aria-label={t('Your devices')}>
          {devices.map((d) => {
            const name = d.name || t('Web browser');
            return (
              <li key={d.id} className="flex items-center gap-3 py-2">
                <div className="min-w-0 flex-1">
                  <p className="truncate">{name}</p>
                  <p className="text-xs text-zinc-500">
                    {d.this_device ? t('This device') : t('Last used {when}', { when: ago(d.last_used_at) })}
                  </p>
                </div>
                <button type="button" className="btn-quiet text-sm" disabled={busy === d.id}
                  aria-label={d.this_device ? t('Sign out {name} (this device)', { name }) : t('Sign out {name}', { name })}
                  onClick={() => signOut(d)}>
                  {t('Sign out')}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <Link to="/link-tv" className="btn-quiet inline-block">{t('Link a TV')}</Link>
    </div>
  );
}

export default function Account({ user, onDeleted }) {
  return (
    <div className="mx-auto w-full max-w-2xl space-y-4">
      <h1 className="sr-only">{t('My account')}</h1>
      <AccountCard user={user} />
      <Devices onSignedOut={onDeleted} />
      <KindleCard user={user} />
      <MoveOverCard />
      <YourData />
      {user.type !== 'root' && <DeleteAccount onDeleted={onDeleted} />}
      <About user={user} />
    </div>
  );
}

// My account > About, for everyone (DESIGN-RULES A7.1): which Bookend this
// is, and where to get help. Admins find more on System > Status.
function About({ user }) {
  const { hash } = useLocation();
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/system/status').then(setStatus).catch((e) => setError(e.message));
  }, []);

  // /account#about (and the old Settings > About address) open here.
  useEffect(() => {
    if (hash !== '#about') return;
    const card = document.getElementById('about');
    if (card && card.scrollIntoView) card.scrollIntoView({ block: 'start' });
  }, [hash, status]);

  const abs = status && status.audiobookshelf;
  return (
    <section id="about" aria-labelledby="about-title" className="card scroll-mt-20 space-y-3">
      <h2 id="about-title" className="text-lg font-medium">{t('About')}</h2>
      <p className="text-sm text-zinc-400">{t('Which Bookend this is. Say the version when you report a bug.')}</p>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <SavedList label={t('About')} rows={[
        [t('Version'), status ? status.version : t('Checking…')],
        abs && ['Audiobookshelf', abs.reachable ? (abs.version ? t('Version {version}', { version: abs.version }) : t('Connected')) : t('Not reachable')],
        ...HelpRows(),
      ]} />
      {user.is_admin && (
        <p className="text-sm text-zinc-400">
          {t('Health, disk space and where Bookend keeps its data are on {page}.', {
            page: <Link to="/system/status" className="text-sky-400 underline underline-offset-2">{t('System, Status')}</Link>,
          })}
        </p>
      )}
    </section>
  );
}

function AccountCard({ user }) {
  return (
    <div className="card">
      <h2 className="mb-1 text-lg font-medium">{t('My account')}</h2>
      <p className="mb-4 text-sm text-zinc-400">
        {user.is_admin
          ? t('Signed in as {name} (admin).', { name: user.username })
          : t('Signed in as {name}.', { name: user.username })}
      </p>
      {user.type === 'guest' ? (
        <p className="text-sm text-zinc-400">{t("Guest accounts can't change their password.")}</p>
      ) : (
        <ChangePassword />
      )}
    </div>
  );
}
