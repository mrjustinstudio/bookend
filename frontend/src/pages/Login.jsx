import { useState } from 'react';
import { api } from '../api.js';
import { withBase } from '../base.js';
import { t } from '../i18n.js';

export default function Login({ onDone, firstRun = false }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api('/auth/login', { method: 'POST', body: { username, password } });
      onDone();
    } catch (err) {
      setError(err.message);
      setPassword('');
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3">
      {firstRun && (
        <p role="note" className="text-sm text-amber-300">
          {t('First time here: sign in with an {name} admin account to set Bookend up. Everyone else can sign in after that.', { name: 'Audiobookshelf' })}
        </p>
      )}
      <p className="text-sm text-zinc-400">{t('Use your {name} user name and password.', { name: 'Audiobookshelf' })}</p>
      <input className="field" placeholder={t('User name')} aria-label={t('User name')} autoComplete="username"
        autoCapitalize="none" value={username} onChange={(e) => setUsername(e.target.value)} />
      <input className="field" type="password" placeholder={t('Password')} aria-label={t('Password')}
        autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <button className="btn w-full" disabled={busy || !username || !password}>{t('Sign in')}</button>
      <p className="text-xs text-zinc-500">{t('Forgot your password? Ask whoever runs this server to reset it.')}</p>
      <p className="text-xs text-zinc-500"><a href={withBase('/privacy')} className="hover:underline">{t('Privacy')}</a></p>
    </form>
  );
}
