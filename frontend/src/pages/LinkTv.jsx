import { useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { api } from '../api.js';
import { t } from '../i18n.js';

// Where someone signs a TV in: the TV shows a short code, and they type it
// here with their password, so nobody types a password with a TV remote.
export default function LinkTv() {
  const [params] = useSearchParams();
  const [code, setCode] = useState(params.get('code') || '');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [linked, setLinked] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api('/auth/tv/link', { method: 'POST', body: { code, password } });
      setLinked(r.device);
      setCode('');
      setPassword('');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card mx-auto max-w-sm space-y-3">
      <h1 className="text-lg font-medium">{t('Link a TV')}</h1>
      {linked ? (
        <>
          <p className="text-emerald-400">{t('{device} is linked to your account.', { device: linked })}</p>
          <p className="text-sm text-zinc-400">{t('The TV finishes signing in on its own in a few seconds.')}</p>
          <div className="flex gap-2">
            <button type="button" className="btn-quiet" onClick={() => setLinked(null)}>{t('Link another TV')}</button>
            <Link to="/account" className="btn-quiet">{t('Your devices')}</Link>
          </div>
        </>
      ) : (
        <>
          <ol className="list-decimal space-y-1 pl-5 text-sm text-zinc-400">
            <li>{t('Open Bookend on the TV. It shows a code.')}</li>
            <li>{t('Type that code here, with your password.')}</li>
          </ol>
          <form onSubmit={submit} noValidate className="space-y-3">
            <input className="field text-center font-mono text-2xl tracking-widest" aria-label={t('Code on the TV')}
              placeholder="XXXX-XXXX" autoCapitalize="characters" autoComplete="off" spellCheck={false}
              maxLength={12} value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} />
            <input className="field" type="password" aria-label={t('Your password')} placeholder={t('Your password')}
              autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            <button className="btn w-full" disabled={busy || !code.trim() || !password}>{t('Link this TV')}</button>
          </form>
          <p className="text-xs text-zinc-500">
            {t('Codes last 10 minutes and work once. You can sign the TV out under Your devices.')}
          </p>
        </>
      )}
    </div>
  );
}
