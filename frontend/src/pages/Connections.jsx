import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { api } from '../api.js';
import { N, dateLocale, t } from '../i18n.js';
import { MailCard } from '../components/Kindle.jsx';
import { Card, CardBody, CardGrid, CardHead, HIDDEN, SavedList, useFocusOnEdit } from '../components/SettingsCards.jsx';
import { Loading, Problem } from '../components/States.jsx';

// What each key is for, and where to get it. {name} is the app the key is
// for; the other names in braces are in NAMES.
const ABOUT = {
  abs_admin: {
    use: N('Lets Bookend make, change and remove people on the Users page, delete an account when its owner asks, and match new audiobooks (the Matching page).'),
    where: N('In {name}: Settings, API Keys, Add API Key. Under “Act on behalf of user”, pick an admin user who has Can Update and Can Delete ticked.'),
  },
  kavita: {
    use: N('Lets Bookend show the comics in {name}. Everyone’s place in a comic is kept in Bookend.'),
    where: N('In {name}: the gear at the top right (Settings), then Auth Keys / OPDS under Account. Copy a key from the list, or press New to make one.'),
  },
  bindarr: {
    use: N('Lets automatic collections use {name}’s lists ({hardcover}, {openLibrary} and trending lists). Bookend only reads them.'),
    where: N('In {name}: Settings, Security, API key, Copy.'),
  },
  google_books: {
    use: N('Optional. Lets Bookend ask {name} whether a book is for adults, for its age rating (Admin, Ratings). Only titles and ISBNs are sent.'),
    where: N('In {console}: make a project, turn on the Books API, then Credentials, Create credentials, API key. The free daily allowance is plenty.'),
  },
};
const APP_NAMES = { abs_admin: 'Audiobookshelf', kavita: 'Kavita', bindarr: 'Bindarr', google_books: 'Google Books' };
const NAMES = { hardcover: 'Hardcover', openLibrary: 'Open Library', console: 'Google Cloud Console' };
const about = (kind, part) => t(ABOUT[kind][part], { name: APP_NAMES[kind], ...NAMES });

function when(seconds) {
  return seconds ? new Date(seconds * 1000).toLocaleString(dateLocale()) : null;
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

  const pill = !info.saved ? t('Not added') : info.ok ? t('Connected') : t('Not working');
  const tone = !info.saved ? 'quiet' : info.ok ? 'good' : 'bad';
  const detail = <span data-testid={`${kind}-detail`}>{info.detail}</span>;

  return (
    <Card labelledBy={`${id}-title`} id={`connect-${kind}`}>
      <CardHead id={`${id}-title`} title={info.name} pill={pill} tone={tone}
        onEdit={!editing && (() => { setError(null); setOpened(true); })}>
        {about(kind, 'use')}
      </CardHead>
      <CardBody>
        {!editing ? (
          <SavedList label={t('{name}, saved', { name: info.name })} rows={[
            [t('Key'), t(HIDDEN)],
            [t('Check'), detail],
            [t('Reached at'), info.url],
            [t('Added'), t('By {name}, {when}', { name: info.saved_by, when: when(info.saved_at) || '' })],
            [t('Last checked'), when(info.checked_at)],
          ]} />
        ) : (
          <form className="space-y-2" onSubmit={save}>
            {info.saved && <p className="text-sm">{detail}</p>}
            <label htmlFor={id} className="block text-sm text-zinc-300">
              {info.saved ? t('Replace the key') : t('Paste the key')}
            </label>
            <input id={id} ref={first} className="field" type="password" autoComplete="off" spellCheck={false}
              value={key} onChange={(e) => setKey(e.target.value)} aria-describedby={`${id}-where`} />
            <p id={`${id}-where`} className="text-xs text-zinc-500">{about(kind, 'where')}</p>
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="btn" disabled={busy || !key.trim()}>{t('Check and save')}</button>
              {info.saved && (
                <>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => run(() => api(`/admin/connections/${kind}/check`, { method: 'POST' }))}>
                    {t('Check again')}
                  </button>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => run(() => api(`/admin/connections/${kind}`, { method: 'DELETE' }))}>
                    {t('Remove')}
                  </button>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => { setKey(''); setError(null); setOpened(false); }}>
                    {t('Cancel')}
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

// Navidrome takes an address and an account, not a key. The password is
// kept on the server like the keys, and never shown again.
function NavidromeCard({ info, onChange }) {
  const [opened, setOpened] = useState(false);
  const [url, setUrl] = useState(info.url || '');
  const [username, setUsername] = useState(info.username || '');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const editing = opened || !info.saved;
  const first = useFocusOnEdit(editing);
  const id = 'key-navidrome';

  const run = async (work, { close = false } = {}) => {
    setBusy(true);
    setError(null);
    try {
      const next = await work();
      onChange(next);
      setPassword('');
      setUrl(next.navidrome.url || '');
      setUsername(next.navidrome.username || '');
      if (close) setOpened(false);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const ready = url.trim() && username.trim() && (info.saved || password);
  const save = (e) => {
    e.preventDefault();
    if (!ready) return;
    run(() => api('/admin/connections/navidrome', {
      method: 'PUT',
      body: { url: url.trim(), username: username.trim(), password },
    }), { close: true });
  };

  const pill = !info.saved ? t('Not added') : info.ok ? t('Connected') : t('Not working');
  const tone = !info.saved ? 'quiet' : info.ok ? 'good' : 'bad';
  const detail = <span data-testid="navidrome-detail">{info.detail}</span>;
  const name = 'Navidrome';

  return (
    <Card labelledBy={`${id}-title`} id="connect-navidrome">
      <CardHead id={`${id}-title`} title={info.name} pill={pill} tone={tone}
        onEdit={!editing && (() => { setError(null); setOpened(true); })}>
        {t('Lets Bookend play the music in {name}, for everyone an admin lets see music (Admin, Users). Bookend keeps each person’s limits.', { name })}
      </CardHead>
      <CardBody>
        {!editing ? (
          <SavedList label={t('{name}, saved', { name: info.name })} rows={[
            [t('Address'), info.url],
            [t('User name'), info.username],
            [t('Password'), t(HIDDEN)],
            [t('Check'), detail],
            [t('Added'), t('By {name}, {when}', { name: info.saved_by, when: when(info.saved_at) || '' })],
            [t('Last checked'), when(info.checked_at)],
          ]} />
        ) : (
          <form className="space-y-3" onSubmit={save}>
            {info.saved && <p className="text-sm">{detail}</p>}
            <div className="space-y-1">
              <label htmlFor={`${id}-url`} className="block text-sm text-zinc-300">{t('{name}’s address', { name })}</label>
              <input id={`${id}-url`} ref={first} className="field" type="url" inputMode="url" autoComplete="off"
                spellCheck={false} placeholder="https://music.example.com" value={url} onChange={(e) => setUrl(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label htmlFor={`${id}-user`} className="block text-sm text-zinc-300">{t('User name')}</label>
              <input id={`${id}-user`} className="field" autoComplete="off" spellCheck={false} autoCapitalize="none"
                value={username} onChange={(e) => setUsername(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label htmlFor={`${id}-password`} className="block text-sm text-zinc-300">{t('Password')}</label>
              <input id={`${id}-password`} className="field" type="password" autoComplete="off" spellCheck={false}
                placeholder={info.saved ? t('Leave empty to keep the saved one') : ''} value={password}
                onChange={(e) => setPassword(e.target.value)} aria-describedby={`${id}-where`} />
            </div>
            <p id={`${id}-where`} className="text-xs text-zinc-500">
              {t('A {name} account Bookend signs in as. It can be your own, or one made for Bookend in {name} (Admin, Users, then +). Everyone’s plays are counted under this account.', { name })}
            </p>
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="btn" disabled={busy || !ready}>{t('Check and save')}</button>
              {info.saved && (
                <>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => run(() => api('/admin/connections/navidrome/check', { method: 'POST' }))}>
                    {t('Check again')}
                  </button>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => run(() => api('/admin/connections/navidrome', { method: 'DELETE' }))}>
                    {t('Remove')}
                  </button>
                  <button type="button" className="btn-quiet" disabled={busy}
                    onClick={() => { setPassword(''); setError(null); setOpened(false); }}>
                    {t('Cancel')}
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
  const { hash } = useLocation();

  useEffect(() => {
    api('/admin/connections').then(setData).catch((e) => setError(e.message));
  }, []);

  // The setup checklist opens a card by its address (#connect-kavita).
  const loaded = Boolean(data);
  useEffect(() => {
    if (!loaded || !hash.startsWith('#connect-')) return;
    const card = document.getElementById(hash.slice(1));
    if (card && card.scrollIntoView) card.scrollIntoView({ block: 'start' });
  }, [hash, loaded]);

  if (!data) {
    return error ? <Problem error={error} /> : <Loading shape="cards" />;
  }
  return (
    <div className="space-y-4">
    <p className="text-sm text-zinc-400">
      {t('New here? The {link} goes through these one at a time.', {
        link: <Link className="text-sky-400 underline underline-offset-2" to="/setup">{t('setup checklist')}</Link>,
      })}
    </p>
    {/* Keys are checked before they're kept, and never shown again. */}
    <CardGrid>
      {['abs_admin', 'kavita', 'bindarr', 'google_books'].filter((kind) => data[kind]).map((kind) => (
        <KeyCard key={kind} kind={kind} info={data[kind]} onChange={setData} />
      ))}
      {data.navidrome && <NavidromeCard info={data.navidrome} onChange={setData} />}
      <MailCard />
    </CardGrid>
    </div>
  );
}
