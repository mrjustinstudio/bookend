import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { MailCard } from '../components/Kindle.jsx';
import { Card, CardBody, CardGrid, CardHead, HIDDEN, SavedList, useFocusOnEdit } from '../components/SettingsCards.jsx';

// What each key is for, and where to get it.
const ABOUT = {
  abs_admin: {
    use: 'Lets Bookend make, change and remove people on the Users page, delete an account when its owner asks, and match new audiobooks (the Matching page).',
    where: 'In Audiobookshelf: Settings, API Keys, Add API Key. Under “Act on behalf of user”, pick an admin user who has Can Update and Can Delete ticked.',
  },
  kavita: {
    use: 'Lets Bookend show the comics in Kavita. Everyone’s place in a comic is kept in Bookend.',
    where: 'In Kavita: the gear at the top right (Settings), then Auth Keys / OPDS under Account. Copy a key from the list, or press New to make one.',
  },
  bindarr: {
    use: 'Lets automatic collections use Bindarr’s lists (Hardcover, Open Library and trending lists). Bookend only reads them.',
    where: 'In Bindarr: Settings, Security, API key, Copy.',
  },
};

function when(seconds) {
  return seconds ? new Date(seconds * 1000).toLocaleString() : null;
}

// One key's card: how it stands and what's saved, and Edit to replace, check
// or remove it. A key that was never added shows its paste box at once.
function KeyCard({ kind, info, onChange }) {
  const [opened, setOpened] = useState(false);
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  // Never added (or just removed): the paste box shows without Edit.
  const editing = opened || !info.saved;
  const first = useFocusOnEdit(editing);
  const id = `key-${kind}`;

  const run = async (work, { close = false } = {}) => {
    setBusy(true);
    setError(null);
    try {
      onChange(await work());
      setKey('');
      if (close) setOpened(false);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const save = (e) => {
    e.preventDefault();
    if (!key.trim()) return;
    run(() => api(`/admin/connections/${kind}`, { method: 'PUT', body: { key: key.trim() } }), { close: true });
  };

  const pill = !info.saved ? 'Not added' : info.ok ? 'Connected' : 'Not working';
  const tone = !info.saved ? 'quiet' : info.ok ? 'good' : 'bad';
  const detail = <span data-testid={`${kind}-detail`}>{info.detail}</span>;

  return (
    <Card labelledBy={`${id}-title`}>
      <CardHead id={`${id}-title`} title={info.name} pill={pill} tone={tone}
        onEdit={!editing && (() => { setError(null); setOpened(true); })}>
        {ABOUT[kind].use}
      </CardHead>
      <CardBody>
        {!editing ? (
          <SavedList label={`${info.name}, saved`} rows={[
            ['Key', HIDDEN],
            ['Check', detail],
            ['Reached at', info.url],
            ['Added', `By ${info.saved_by}, ${when(info.saved_at)}`],
            ['Last checked', when(info.checked_at)],
          ]} />
        ) : (
          <form className="space-y-2" onSubmit={save}>
            {info.saved && <p className="text-sm">{detail}</p>}
            <label htmlFor={id} className="block text-sm text-zinc-300">
              {info.saved ? 'Replace the key' : 'Paste the key'}
            </label>
            <input id={id} ref={first} className="field" type="password" autoComplete="off" spellCheck={false}
              value={key} onChange={(e) => setKey(e.target.value)} aria-describedby={`${id}-where`} />
            <p id={`${id}-where`} className="text-xs text-zinc-500">{ABOUT[kind].where}</p>
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="btn" disabled={busy || !key.trim()}>Check and save</button>
              {info.saved && (
                <>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => run(() => api(`/admin/connections/${kind}/check`, { method: 'POST' }))}>
                    Check again
                  </button>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => run(() => api(`/admin/connections/${kind}`, { method: 'DELETE' }))}>
                    Remove
                  </button>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => { setKey(''); setError(null); setOpened(false); }}>
                    Cancel
                  </button>
                </>
              )}
            </div>
          </form>
        )}
      </CardBody>
    </Card>
  );
}

export default function Connections() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/admin/connections').then(setData).catch((e) => setError(e.message));
  }, []);

  if (!data) {
    return error ? <p role="alert" className="text-sm text-red-400">{error}</p> : <p className="text-sm text-zinc-400">Loading…</p>;
  }
  return (
    // Keys are checked before they're kept, and never shown again.
    <CardGrid>
      {['abs_admin', 'kavita', 'bindarr'].filter((kind) => data[kind]).map((kind) => (
        <KeyCard key={kind} kind={kind} info={data[kind]} onChange={setData} />
      ))}
      <MailCard />
    </CardGrid>
  );
}
