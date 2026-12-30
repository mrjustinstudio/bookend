import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import { withBase } from '../base.js';
import { formatSize } from '../format.js';
import { t } from '../i18n.js';
import { PillTab, PillTabs } from '../components/PillTabs.jsx';
import { Card, CardBody, CardGrid, CardHead, SavedList } from '../components/SettingsCards.jsx';
import { Loading, Problem } from '../components/States.jsx';
import { when } from './Backups.jsx';

// System > Status, for admins (DESIGN-RULES B4.1): whether everything Bookend
// uses answers, which Bookend this is and what it runs on, the room left on
// its disk, and where to get help. Everyone else finds the version on
// My account, under About.

export const GUIDES_URL = 'https://wiki.mrjustin.studio/bookend';
export const ISSUES_URL = 'https://github.com/mrjustinstudio/bookend/issues';

const LINK = 'text-sky-400 hover:underline';
// A size, with nothing at all said as 0 bytes (a full disk, say).
const size = (n) => formatSize(n) || t('0 bytes');

// The System pages' title and tabs. `page`: the open tab's name, for the
// browser tab's title (the heading says System).
export function SystemTabs({ page }) {
  return (
    <div className="space-y-3">
      <h1 className="text-xl font-semibold" data-title={page}>{t('System')}</h1>
      <PillTabs label={t('System pages')}>
        <PillTab to="/system/status">{t('Status')}</PillTab>
        <PillTab to="/system/updates">{t('Updates')}</PillTab>
      </PillTabs>
    </div>
  );
}

// Guides, bug reports and the privacy page: on Status and on My account.
export function HelpRows() {
  return [
    [t('Guides'), <a key="g" className={LINK} href={GUIDES_URL} target="_blank" rel="noreferrer">{t('Install, connect apps, accounts and more')}</a>],
    [t('Bugs and questions'), <a key="i" className={LINK} href={ISSUES_URL} target="_blank" rel="noreferrer">{t('Report a bug or ask a question')}</a>],
    [t('Privacy'), <a key="p" className={LINK} href={withBase('/privacy')}>{t('What {app} keeps, and never shares', { app: 'Bookend' })}</a>],
  ];
}

// Copy diagnostics (STUDIO-GAPS gap 7, as in The Vault): the server writes a
// plain-text report with names, addresses, keys and file paths left out; this
// copies it and shows exactly what was copied. Where the browser won't copy
// (a plain http:// address), the text is shown selected, to copy by hand.
export function Diagnostics() {
  const [text, setText] = useState(null);
  const [copied, setCopied] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const box = useRef(null);

  const copy = async () => {
    setBusy(true);
    setError(null);
    try {
      const report = (await api('/system/diagnostics')).text;
      setText(report);
      try {
        await navigator.clipboard.writeText(report);
        setCopied(true);
      } catch {
        setCopied(false);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (copied === false && box.current) {
      box.current.focus();
      box.current.select();
    }
  }, [copied, text]);

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn-quiet" onClick={copy} disabled={busy}>
          {busy ? t('Copying…') : t('Copy diagnostics')}
        </button>
        <span className="text-sm text-zinc-400">{t('For a bug report. Names, addresses, keys and file paths are left out.')}</span>
      </div>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {text !== null && (
        <>
          <p role="status" className="text-sm">
            {copied
              ? t('Copied. Paste it into your bug report.')
              : t('Your browser didn’t let {app} copy it. Select the text below and copy it.', { app: 'Bookend' })}
          </p>
          <label className="block">
            <span className="sr-only">{t('Diagnostics')}</span>
            <textarea ref={box} readOnly rows={8} className="field w-full font-mono text-xs" value={text} />
          </label>
        </>
      )}
    </div>
  );
}

const answers = (c) => (!c.set_up ? t('Not set up') : c.reachable ? t('Connected') : t('Not reachable'));

export default function Status() {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/system/status').then(setStatus).catch(setError);
  }, []);

  if (error) return (<div className="space-y-6"><SystemTabs page={t('Status')} /><Problem error={error} /></div>);
  if (!status) return (<div className="space-y-6"><SystemTabs page={t('Status')} /><Loading shape="cards" /></div>);

  const abs = status.audiobookshelf;
  const others = [['Kavita', status.kavita], ['Bindarr', status.bindarr], ['Navidrome', status.navidrome]]
    .filter(([, c]) => c);
  const problems = others.filter(([, c]) => c.set_up && !c.reachable);
  const google = status.google_books;
  const googleProblem = google && google.set_up && !google.ok;
  const mail = status.mail;
  const db = status.database || {};
  const server = status.server || {};
  const disk = server.disk;
  const backups = status.backups;
  const updates = status.updates;
  const low = disk && disk.total > 0 && disk.free / disk.total < 0.1;
  return (
    <div className="space-y-6">
      <SystemTabs page={t('Status')} />
      <CardGrid>
        <Card labelledBy="status-health">
          <CardHead id="status-health" title={t('Health')} pill={status.ok ? t('Working') : t('Needs a look')} tone={status.ok ? 'good' : 'bad'}>
            {t('Whether {app}’s database, the servers it reads your books and music from, and the services it uses are working.', { app: 'Bookend' })}
          </CardHead>
          <CardBody>
            <SavedList label={t('Health, checked')} rows={[
              [t('Database'), db.reachable ? t('Working') : t('Not answering')],
              ['Audiobookshelf', abs.reachable ? (abs.version ? t('Version {version}', { version: abs.version }) : t('Connected')) : t('Not reachable')],
              ...others.map(([name, c]) => [name, answers(c)]),
              google && ['Google Books', !google.set_up ? t('Not set up') : google.ok ? t('Key works') : t('Key not working')],
              mail && [t('Mail'), mail.set_up ? t('Set up') : t('Not set up')],
            ]} />
            {!abs.reachable && <p role="alert" className="text-sm text-red-400">{abs.error}</p>}
            {problems.map(([name, c]) => (
              <p key={name} role="alert" className="text-sm text-red-400">{name}: {c.detail}</p>
            ))}
            {googleProblem && <p role="alert" className="text-sm text-red-400">Google Books: {google.detail}</p>}
            {(problems.length > 0 || !abs.reachable || googleProblem) && (
              <p className="text-sm"><Link className={LINK} to="/connections">{t('Check the connections')}</Link></p>
            )}
          </CardBody>
        </Card>
        <Card labelledBy="status-about">
          <CardHead id="status-about" title={t('About')}>
            {t('Which {app} this is and what it runs on. Say the version when you report a bug.', { app: 'Bookend' })}
          </CardHead>
          <CardBody>
            <SavedList label={t('About, saved')} rows={[
              [t('Version'), status.version],
              updates && updates.newer && [t('New version'), (
                <Link key="u" className={LINK} to="/system/updates">
                  {t('{app} {version} is out: what’s new', { app: 'Bookend', version: updates.latest })}
                </Link>
              )],
              [t('Database'), db.reachable
                ? (db.schema_version ? t('Version {version}, {size}', { version: db.schema_version, size: size(db.size) }) : size(db.size))
                : t('Not answering')],
              backups && [t('Last backup'), (
                <Link key="b" className={LINK} to="/backups">{backups.last ? when(backups.last.created) : t('None yet')}</Link>
              )],
              server.runtime && [t('Runs on'), server.runtime],
              server.data_folder && [t('Data folder'), <span key="d" className="break-all font-mono text-xs">{server.data_folder}</span>],
              server.log_folder && [t('Log files'), <span key="l" className="break-all font-mono text-xs">{server.log_folder}</span>],
            ]} />
          </CardBody>
        </Card>
        <Card labelledBy="status-disk">
          <CardHead id="status-disk" title={t('Disk space')} pill={low ? t('Nearly full') : undefined} tone={low ? 'bad' : undefined}>
            {t('The room left where {app} keeps its database, backups and covers. Your books are on the servers that hold them.', { app: 'Bookend' })}
          </CardHead>
          <CardBody>
            {disk ? (
              <SavedList label={t('Disk space, checked')} rows={[
                [t('Free'), t('{free} of {total}', { free: size(disk.free), total: size(disk.total) })],
              ]} />
            ) : (
              <p className="text-sm text-zinc-400">{t('{app} couldn’t read the disk’s size.', { app: 'Bookend' })}</p>
            )}
          </CardBody>
        </Card>
        <Card labelledBy="status-help">
          <CardHead id="status-help" title={t('More info')}>
            {t('Guides, bug reports and what {app} keeps.', { app: 'Bookend' })}
          </CardHead>
          <CardBody>
            <SavedList label={t('Help links')} rows={HelpRows()} />
            <Diagnostics />
          </CardBody>
        </Card>
      </CardGrid>
    </div>
  );
}
