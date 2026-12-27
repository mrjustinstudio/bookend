import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { api } from '../api.js';
import { SendIcon } from './icons.jsx';
import { Spinner } from './Searching.jsx';
import { Card, CardBody, CardHead, HIDDEN, SavedList } from './SettingsCards.jsx';

// Send to Kindle: the mail account (Connections), each person's Kindle
// address (My account) and the button on a book.

const shortName = (provider) => provider.name.replace(/ \(.*\)$/, '');

// --- Connections: the mail account books are sent from -------------------------

export function MailCard() {
  const [saved, setSaved] = useState(null);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(null);
  const [password, setPassword] = useState('');
  const [testTo, setTestTo] = useState('');
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);

  const show = (s) => {
    setSaved(s);
    setForm({
      smtp_provider: s.smtp_provider || '',
      smtp_host: s.smtp_host || '',
      smtp_port: String(s.smtp_port || 587),
      smtp_security: s.smtp_security || 'starttls',
      smtp_username: s.smtp_username || '',
      smtp_from: s.smtp_from || '',
      smtp_from_name: s.smtp_from_name || '',
    });
    setPassword('');
  };

  useEffect(() => {
    api('/admin/mail').then(show).catch((err) => setError(err.message));
  }, []);

  const set = (name) => (e) => setForm({ ...form, [name]: e.target.value });

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const provider = saved && saved.providers.find((p) => p.id === form.smtp_provider);
  const other = provider && provider.id === 'other';
  const askLogin = provider && provider.works !== false && (other || provider.username === null);

  const save = (e) => {
    e.preventDefault();
    const port = Number(form.smtp_port);
    if (other && (!Number.isInteger(port) || port < 1 || port > 65535)) {
      setError('The port is a number from 1 to 65535.');
      return;
    }
    run(async () => {
      const body = { ...form, smtp_port: other ? port : null, smtp_password: password || null };
      show(await api('/admin/mail', { method: 'PUT', body }));
      setEditing(false);
      setNotice('Saved. Send a test email to check it.');
    });
  };

  const test = () =>
    run(async () => {
      await api('/admin/mail/test', { method: 'POST', body: { to: testTo.trim() }, timeout: 120_000 });
      setNotice('Test email sent. Check that inbox (and its spam folder).');
    });

  const stop = () =>
    run(async () => {
      show(await api('/admin/mail', { method: 'DELETE' }));
      setEditing(false);
      setNotice('Send to Kindle is off. The mail account and its password are forgotten.');
    });

  const field = (name, label, props = {}) => (
    <label className="block text-sm">
      <span className="mb-1 block text-zinc-400">{label}</span>
      <input className="field" value={form[name]} onChange={set(name)} {...props} />
    </label>
  );

  const messages = (
    <>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {notice && <p role="status" className="text-sm text-emerald-400">{notice}</p>}
    </>
  );

  return (
    <Card labelledBy="mail-title">
      <CardHead id="mail-title" title="Email, for Send to Kindle"
        pill={saved && (saved.ready ? 'On' : 'Not set up')} tone={saved && saved.ready ? 'good' : 'quiet'}
        onEdit={saved && saved.ready && !editing && (() => { setNotice(null); setEditing(true); })}>
        The mail account Bookend sends books from. Each person adds their Kindle address on My account and approves
        this sending address on Amazon.
      </CardHead>
      <CardBody>
      {!form ? (
        <p className="text-sm text-zinc-400">{error || 'Loading…'}</p>
      ) : saved.ready && !editing ? (
        <>
          <SavedList label="Email, saved" rows={[
            ['Sends with', provider ? provider.name : saved.smtp_provider],
            other && ['Mail server', `${saved.smtp_host}:${saved.smtp_port}`],
            ['From', saved.smtp_from_name ? `${saved.smtp_from_name} <${saved.smtp_from}>` : saved.smtp_from],
            saved.smtp_username && ['Login', saved.smtp_username],
            ['Password', saved.smtp_password_set ? HIDDEN : 'None'],
          ]} />
          {messages}
          <div className="flex flex-wrap items-end gap-2 border-t border-zinc-800 pt-3">
            <label className="block min-w-48 flex-1 text-sm">
              <span className="mb-1 block text-zinc-400">Send a test to</span>
              <input className="field" type="email" aria-label="Test email address" placeholder="you@example.com"
                value={testTo} onChange={(e) => setTestTo(e.target.value)} />
            </label>
            <button type="button" className="btn-quiet" disabled={busy || !testTo.trim()} onClick={test}>
              Send test email
            </button>
          </div>
        </>
      ) : (
        <form className="space-y-3" onSubmit={save}>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-400">Send email with</span>
            <select className="field" aria-label="Mail provider" value={form.smtp_provider} onChange={set('smtp_provider')}>
              <option value="">Pick one…</option>
              {saved.providers.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </label>
          {provider && (
            <p className="text-sm text-zinc-400">
              {provider.help}{' '}
              {provider.link && (
                <a href={provider.link} target="_blank" rel="noreferrer" className="text-sky-400 hover:underline">
                  {shortName(provider)}'s help page
                </a>
              )}
            </p>
          )}
          {provider && provider.works !== false && (
            <>
              {other && (
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="sm:col-span-2">{field('smtp_host', 'Mail server', { placeholder: 'smtp.example.com' })}</div>
                  {field('smtp_port', 'Port', { inputMode: 'numeric' })}
                  <label className="block text-sm sm:col-span-3">
                    <span className="mb-1 block text-zinc-400">Security</span>
                    <select className="field" aria-label="Mail security" value={form.smtp_security} onChange={set('smtp_security')}>
                      <option value="starttls">STARTTLS (usually port 587)</option>
                      <option value="ssl">SSL (usually port 465)</option>
                      <option value="none">None (a mail relay at home)</option>
                    </select>
                  </label>
                </div>
              )}
              <div className="grid gap-3 sm:grid-cols-2">
                {field('smtp_from', 'Send from this address', { type: 'email', autoComplete: 'off', placeholder: 'books@example.com' })}
                {field('smtp_from_name', 'Name emails show', { placeholder: 'Bookend' })}
              </div>
              {askLogin && field('smtp_username', other ? 'Mail user name (if it needs one)' : `SMTP login from ${shortName(provider)}`, { autoComplete: 'off' })}
              <label className="block text-sm">
                <span className="mb-1 block text-zinc-400">{provider.password}</span>
                <input className="field" type="password" autoComplete="new-password" aria-label="Mail password or key"
                  placeholder={saved.smtp_password_set ? 'Saved (paste a new one to change it)' : `Paste the ${provider.password.toLowerCase()}`}
                  value={password} onChange={(e) => setPassword(e.target.value)} />
              </label>
            </>
          )}
          {messages}
          <div className="flex flex-wrap gap-2">
            <button className="btn" disabled={busy || !provider || provider.works === false}>Save email</button>
            {saved.ready && (
              <>
                <button type="button" className="btn-quiet" disabled={busy}
                  onClick={() => { show(saved); setError(null); setEditing(false); }}>Cancel</button>
                <button type="button" className="btn-quiet" disabled={busy} onClick={stop}>Stop sending</button>
              </>
            )}
          </div>
        </form>
      )}
      </CardBody>
    </Card>
  );
}

// --- My account: the person's Kindle address ----------------------------------

export function KindleCard({ user }) {
  const [info, setInfo] = useState(null);
  const [address, setAddress] = useState('');
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);

  const { hash } = useLocation();

  useEffect(() => {
    api('/me/kindle')
      .then((k) => {
        setInfo(k);
        setAddress(k.address || '');
      })
      .catch((e) => setError(e.message));
  }, []);

  // The book page's "Open My account" (and the phone app) come straight here.
  const loaded = Boolean(info);
  useEffect(() => {
    if (hash !== '#kindle' || !loaded) return;
    const card = document.getElementById('kindle');
    if (card && card.scrollIntoView) card.scrollIntoView({ block: 'start' });
  }, [hash, loaded]);

  const save = async (value) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const k = await api('/me/kindle', { method: 'PUT', body: { address: value } });
      setInfo(k);
      setAddress(k.address || '');
      setNotice(k.address ? 'Saved.' : 'Removed.');
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div id="kindle" className="card scroll-mt-20 space-y-3">
      <h2 className="text-lg font-medium">Send to Kindle</h2>
      {!info ? (
        <p className="text-sm text-zinc-400">{error || 'Loading…'}</p>
      ) : (
        <>
          <p className="text-sm text-zinc-400">
            Send a book’s EPUB or PDF to your Kindle from its page. Kindle’s email service takes files up to{' '}
            {info.max_mb} MB. Your place in the book isn’t shared between Bookend and Kindle.
          </p>
          {!info.ready && (
            <p className="text-sm text-amber-400">
              Send to Kindle isn’t set up on this server yet.
              {user && user.is_admin ? (
                <> Set it up on <Link className="underline" to="/settings/connections">Settings, Connections</Link>, under Email.</>
              ) : ' Ask whoever runs Bookend.'}
            </p>
          )}
          {!info.allowed && (
            <p className="text-sm text-amber-400">
              Sending books is turned off for your account (it goes with saving books to a phone).
            </p>
          )}
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); save(address.trim()); }}>
            <label className="block text-sm">
              <span className="mb-1 block text-zinc-400">Your Send-to-Kindle address</span>
              <input className="field" type="email" autoComplete="off" spellCheck={false} placeholder="name@kindle.com"
                value={address} onChange={(e) => setAddress(e.target.value)} />
            </label>
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            {notice && <p role="status" className="text-sm text-emerald-400">{notice}</p>}
            <div className="flex flex-wrap gap-2">
              <button className="btn" disabled={busy || !address.trim() || address.trim() === info.address}>Save</button>
              {info.address && (
                <button type="button" className="btn-quiet" disabled={busy} onClick={() => save('')}>Remove</button>
              )}
            </div>
          </form>
          <ol className="list-decimal space-y-1 pl-5 text-sm text-zinc-400" aria-label="How to set up Send to Kindle">
            <li>
              On Amazon, open{' '}
              <a className="text-sky-400 hover:underline" href={info.amazon_settings} target="_blank" rel="noreferrer">
                Manage Your Content and Devices
              </a>, then Preferences.
            </li>
            <li>Open Personal Document Settings. Your Send-to-Kindle address is listed there; type it above.</li>
            <li>
              Under Approved Personal Document E-mail List, add{' '}
              {info.sender ? <b className="text-zinc-200">{info.sender}</b> : 'the address Bookend sends from (shown here once it’s set up)'}.
              Amazon only delivers from approved addresses.
            </li>
          </ol>
        </>
      )}
    </div>
  );
}

// --- A book's page: the Send to Kindle button -----------------------------------

const FORMAT_NAMES = (formats) => formats.map((f) => f.toUpperCase()).join(' and ');

// The button (for the book page's row) and what it has to say (under the row).
// Nothing shows unless the book has an ebook, the person may send books, and
// the server has a mail account.
export function useSendToKindle(book, user) {
  const [info, setInfo] = useState(null);
  const [sending, setSending] = useState(false);
  const [note, setNote] = useState(null);
  const ebook = book && book.ebook;
  const bookId = book && book.id;
  const allowed = Boolean(ebook && user && user.can_download);

  useEffect(() => {
    if (!allowed) return undefined;
    let live = true;
    api('/me/kindle').then((k) => live && setInfo(k)).catch(() => live && setInfo(null));
    return () => { live = false; };
  }, [allowed]);

  if (!allowed || !info || !info.ready) return { button: null, note: null };

  // A note belongs to the book it was about; another book's page starts clean.
  const say = (n) => setNote(n && { ...n, bookId });
  const send = async () => {
    const fmt = (ebook.format || '').toLowerCase();
    if (!info.formats.includes(fmt)) {
      say({ bad: true, text: `Kindle’s email service doesn’t take ${fmt.toUpperCase() || 'these'} files, only ${FORMAT_NAMES(info.formats)}.` });
      return;
    }
    if (ebook.size && ebook.size > info.max_mb * 1024 * 1024) {
      say({ bad: true, text: `This ebook is ${Math.round(ebook.size / (1024 * 1024))} MB, and Kindle’s email service takes up to ${info.max_mb} MB.` });
      return;
    }
    if (!info.address) {
      say({ bad: true, text: 'Add your Kindle address on My account first.', link: true });
      return;
    }
    setSending(true);
    say(null);
    try {
      const r = await api(`/items/${book.id}/send-to-kindle`, { method: 'POST', timeout: 300_000 });
      say({
        text: `Sent to ${r.to}. It shows up on your Kindle in a few minutes. If it doesn’t, check that ${info.sender} is on your Approved Personal Document E-mail List on Amazon.`,
      });
    } catch (e) {
      say({ bad: true, text: e.message, link: e.status === 409 && /My account/.test(e.message) });
    } finally {
      setSending(false);
    }
  };

  return {
    button: (
      <button className="btn-quiet gap-2" disabled={sending} onClick={send}>
        {sending ? <><Spinner />Sending…</> : <><SendIcon />Send to Kindle</>}
      </button>
    ),
    note: note && note.bookId === bookId && (
      <p role={note.bad ? 'alert' : 'status'} className={`max-w-xl text-sm ${note.bad ? 'text-red-400' : 'text-emerald-400'}`}>
        {note.text}{' '}
        {note.link && <Link className="underline hover:text-sky-400" to="/account#kindle">Open My account</Link>}
      </p>
    ),
  };
}
