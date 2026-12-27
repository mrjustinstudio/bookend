import { useState } from 'react';
import { api } from '../api.js';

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
          First time here: sign in with an Audiobookshelf admin account to set Bookend up. Everyone else
          can sign in after that.
        </p>
      )}
      <p className="text-sm text-zinc-400">Use your Audiobookshelf user name and password.</p>
      <input className="field" placeholder="User name" aria-label="User name" autoComplete="username"
        autoCapitalize="none" value={username} onChange={(e) => setUsername(e.target.value)} />
      <input className="field" type="password" placeholder="Password" aria-label="Password"
        autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <button className="btn w-full" disabled={busy || !username || !password}>Sign in</button>
      <p className="text-xs text-zinc-500">Forgot your password? Ask whoever runs this server to reset it.</p>
      <p className="text-xs text-zinc-500"><a href="/privacy" className="hover:underline">Privacy</a></p>
    </form>
  );
}
