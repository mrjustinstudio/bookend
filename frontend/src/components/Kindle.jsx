import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { api } from '../api.js';
import { currentLanguage, midSentence, t } from '../i18n.js';
import { SendIcon } from './icons.jsx';
import { Spinner } from './Searching.jsx';
import { Card, CardBody, CardHead, HIDDEN, SavedList } from './SettingsCards.jsx';
import { Loading, Problem } from './States.jsx';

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
      setError(t('The port is a number from 1 to 65535.'));
      return;
    }
    run(async () => {
      const body = { ...form, smtp_port: other ? port : null, smtp_password: password || null };
      show(await api('/admin/mail', { method: 'PUT', body }));
      setEditing(false);
      setNotice(t('Saved. Send a test email to check it.'));
    });
  };

  const test = () =>
    run(async () => {
      await api('/admin/mail/test', { method: 'POST', body: { to: testTo.trim() }, timeout: 120_000 });
      setNotice(t('Test email sent. Check that inbox (and its spam folder).'));
    });

  const stop = () =>
    run(async () => {
      show(await api('/admin/mail', { method: 'DELETE' }));
      setEditing(false);
      setNotice(t('Send to Kindle is off. The mail account and its password are forgotten.'));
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
    <Card labelledBy="mail-title" id="connect-mail">
      <CardHead id="mail-title" title={t('Email, for Send to Kindle')}
        pill={saved && (saved.ready ? t('On') : t('Not set up'))} tone={saved && saved.ready ? 'good' : 'quiet'}
        onEdit={saved && saved.ready && !editing && (() => { setNotice(null); setEditing(true); })}>
        {t('The mail account Bookend sends books from. Each person adds their Kindle address on My account and approves this sending address on Amazon.')}
      </CardHead>
      <CardBody>
      {!form ? (
        error ? <Problem error={error} /> : <Loading shape="lines" count={3} />
      ) : saved.ready && !editing ? (
        <>
          <SavedList label={t('Email, saved')} rows={[
            [t('Sends with'), provider ? provider.name : saved.smtp_provider],
            other && [t('Mail server'), `${saved.smtp_host}:${saved.smtp_port}`],
            [t('From'), saved.smtp_from_name ? `${saved.smtp_from_name} <${saved.smtp_from}>` : saved.smtp_from],
            saved.smtp_username && [t('Login'), saved.smtp_username],
            [t('Password'), saved.smtp_password_set ? t(HIDDEN) : t('None')],
          ]} />
          {messages}
          <div className="flex flex-wrap items-end gap-2 border-t border-zinc-800 pt-3">
            <label className="block min-w-48 flex-1 text-sm">
              <span className="mb-1 block text-zinc-400">{t('Send a test to')}</span>
              <input className="field" type="email" aria-label={t('Test email address')} placeholder="you@example.com"
                value={testTo} onChange={(e) => setTestTo(e.target.value)} />
            </label>
            <button type="button" className="btn-quiet" disabled={busy || !testTo.trim()} onClick={test}>
              {t('Send test email')}
            </button>
          </div>
        </>
      ) : (
        <form className="space-y-3" onSubmit={save}>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-400">{t('Send email with')}</span>
            <select className="field" aria-label={t('Mail provider')} value={form.smtp_provider} onChange={set('smtp_provider')}>
              <option value="">{t('Pick one…')}</option>
              {saved.providers.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </label>
          {provider && (
            <p className="text-sm text-zinc-400">
              {provider.help}{' '}
              {provider.link && (
                <a href={provider.link} target="_blank" rel="noreferrer" className="text-sky-400 underline underline-offset-2">
                  {t("{name}'s help page", { name: shortName(provider) })}
                </a>
              )}
            </p>
          )}
          {provider && provider.works !== false && (
            <>
              {other && (
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="sm:col-span-2">{field('smtp_host', t('Mail server'), { placeholder: 'smtp.example.com' })}</div>
                  {field('smtp_port', t('Port'), { inputMode: 'numeric' })}
                  <label className="block text-sm sm:col-span-3">
                    <span className="mb-1 block text-zinc-400">{t('Security')}</span>
                    <select className="field" aria-label={t('Mail security')} value={form.smtp_security} onChange={set('smtp_security')}>
                      <option value="starttls">{t('STARTTLS (usually port 587)')}</option>
                      <option value="ssl">{t('SSL (usually port 465)')}</option>
                      <option value="none">{t('None (a mail relay at home)')}</option>
                    </select>
                  </label>
                </div>
              )}
              <div className="grid gap-3 sm:grid-cols-2">
                {field('smtp_from', t('Send from this address'), { type: 'email', autoComplete: 'off', placeholder: 'books@example.com' })}
                {field('smtp_from_name', t('Name emails show'), { placeholder: 'Bookend' })}
              </div>
              {askLogin && field('smtp_username', other ? t('Mail user name (if it needs one)') : t('SMTP login from {name}', { name: shortName(provider) }), { autoComplete: 'off' })}
              <label className="block text-sm">
                <span className="mb-1 block text-zinc-400">{provider.password}</span>
                <input className="field" type="password" autoComplete="new-password" aria-label={t('Mail password or key')}
                  placeholder={saved.smtp_password_set ? t('Saved (paste a new one to change it)') : t('Paste the {what}', { what: midSentence(provider.password) })}
                  value={password} onChange={(e) => setPassword(e.target.value)} />
              </label>
            </>
          )}
          {messages}
          <div className="flex flex-wrap gap-2">
            <button className="btn" disabled={busy || !provider || provider.works === false}>{t('Save email')}</button>
            {saved.ready && (
              <>
                <button type="button" className="btn-quiet" disabled={busy}
                  onClick={() => { show(saved); setError(null); setEditing(false); }}>{t('Cancel')}</button>
                <button type="button" className="btn-quiet" disabled={busy} onClick={stop}>{t('Stop sending')}</button>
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
      setNotice(k.address ? t('Saved.') : t('Removed.'));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div id="kindle" className="card scroll-mt-20 space-y-3">
      <h2 className="text-lg font-medium">{t('Send to Kindle')}</h2>
      {!info ? (
        error ? <Problem error={error} /> : <Loading shape="lines" count={3} />
      ) : (
        <>
          <p className="text-sm text-zinc-400">
            {t('Send a book’s EPUB or PDF to your Kindle from its page. Kindle’s email service takes files up to {mb} MB. Your place in the book isn’t shared between Bookend and Kindle.', { mb: info.max_mb })}
          </p>
          {!info.ready && (
            <p className="text-sm text-amber-400">
              {t('Send to Kindle isn’t set up on this server yet.')}{' '}
              {user && user.is_admin
                ? t('Set it up on {page}, under Email.', { page: <Link className="underline" to="/connections">{t('Admin, Connections')}</Link> })
                : t('Ask whoever runs Bookend.')}
            </p>
          )}
          {!info.allowed && (
            <p className="text-sm text-amber-400">
              {t('Sending books is turned off for your account (it goes with saving books to a phone).')}
            </p>
          )}
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); save(address.trim()); }}>
            <label className="block text-sm">
              <span className="mb-1 block text-zinc-400">{t('Your Send-to-Kindle address')}</span>
              <input className="field" type="email" autoComplete="off" spellCheck={false} placeholder="name@kindle.com"
                value={address} onChange={(e) => setAddress(e.target.value)} />
            </label>
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            {notice && <p role="status" className="text-sm text-emerald-400">{notice}</p>}
            <div className="flex flex-wrap gap-2">
              <button className="btn" disabled={busy || !address.trim() || address.trim() === info.address}>{t('Save')}</button>
              {info.address && (
                <button type="button" className="btn-quiet" disabled={busy} onClick={() => save('')}>{t('Remove')}</button>
              )}
            </div>
          </form>
          <ol className="list-decimal space-y-1 pl-5 text-sm text-zinc-400" aria-label={t('How to set up Send to Kindle')}>
            <li>
              {t('On Amazon, open {page}, then Preferences.', {
                page: (
                  <a className="text-sky-400 underline underline-offset-2" href={info.amazon_settings} target="_blank" rel="noreferrer">
                    {t('Manage Your Content and Devices')}
                  </a>
                ),
              })}
            </li>
            <li>{t('Open Personal Document Settings. Your Send-to-Kindle address is listed there; type it above.')}</li>
            <li>
              {t('Under Approved Personal Document E-mail List, add {sender}. Amazon only delivers from approved addresses.', {
                sender: info.sender
                  ? <b className="text-zinc-200">{info.sender}</b>
                  : t('the address Bookend sends from (shown here once it’s set up)'),
              })}
            </li>
          </ol>
        </>
      )}
    </div>
  );
}

// --- A book's page: the Send to Kindle button -----------------------------------

// "EPUB and PDF", in the language in use.
const FORMAT_NAMES = (formats) =>
  new Intl.ListFormat(currentLanguage(), { type: 'conjunction' }).format(formats.map((f) => f.toUpperCase()));

// The button (for the book page's row) and what it has to say (under the row).
// Nothing shows unless the book has an ebook, the person may send books, and
// the server has a mail account.
export function useSendToKindle(book, user) {
  const [info, setInfo] = useState(null);
  // The book being sent, if any.
  const [sending, setSending] = useState(null);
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

  if (!allowed || !info || !info.ready) return { item: null, note: null };

  // A note belongs to the book it was about; another book's page starts clean.
  const say = (n) => setNote(n && { ...n, bookId });
  const send = async () => {
    const fmt = (ebook.format || '').toLowerCase();
    if (!info.formats.includes(fmt)) {
      const formats = FORMAT_NAMES(info.formats);
      say({
        bad: true,
        text: fmt
          ? t('Kindle’s email service doesn’t take {format} files, only {formats}.', { format: fmt.toUpperCase(), formats })
          : t('Kindle’s email service doesn’t take these files, only {formats}.', { formats }),
      });
      return;
    }
    if (ebook.size && ebook.size > info.max_mb * 1024 * 1024) {
      say({ bad: true, text: t('This ebook is {size} MB, and Kindle’s email service takes up to {mb} MB.', { size: Math.round(ebook.size / (1024 * 1024)), mb: info.max_mb }) });
      return;
    }
    if (!info.address) {
      say({ bad: true, text: t('Add your Kindle address on My account first.'), link: true });
      return;
    }
    setSending(bookId);
    say(null);
    try {
      const r = await api(`/items/${book.id}/send-to-kindle`, { method: 'POST', timeout: 300_000 });
      say({
        text: t('Sent to {to}. It shows up on your Kindle in a few minutes. If it doesn’t, check that {sender} is on your Approved Personal Document E-mail List on Amazon.', { to: r.to, sender: info.sender }),
      });
    } catch (e) {
      say({ bad: true, text: e.message, link: e.code === 'kindle-address' });
    } finally {
      setSending(null);
    }
  };

  return {
    // For the book page's "…" menu, which closes once it's picked: the note
    // below says it's sending, then how it went.
    item: { label: sending ? t('Sending…') : t('Send to Kindle'), icon: sending ? <Spinner /> : <SendIcon />, onSelect: send, disabled: Boolean(sending) },
    note: sending === bookId ? (
      <p role="status" className="flex max-w-xl items-center gap-2 text-sm text-zinc-400"><Spinner />{t('Sending to your Kindle…')}</p>
    ) : note && note.bookId === bookId && (
      <p role={note.bad ? 'alert' : 'status'} className={`max-w-xl text-sm ${note.bad ? 'text-red-400' : 'text-emerald-400'}`}>
        {note.text}{' '}
        {note.link && <Link className="underline hover:text-sky-400" to="/account#kindle">{t('Open My account')}</Link>}
      </p>
    ),
  };
}
