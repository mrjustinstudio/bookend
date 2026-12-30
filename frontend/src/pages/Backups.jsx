import { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { Card, CardBody, CardGrid, CardHead, SavedList, useFocusOnEdit } from '../components/SettingsCards.jsx';
import { formatSize } from '../format.js';
import { withBase } from '../base.js';
import { N, dateLocale, labels, t } from '../i18n.js';
import { Loading, Problem, useToast } from '../components/States.jsx';
import ConfirmDialog from '../components/Confirm.jsx';
import { Link } from 'react-router';
import { UPDATES_CHANGED } from '../events.js';

// Admin > Backups: Bookend's database (accounts, settings,
// collections, reports, comic places and the saved keys), never the books.

const KINDS = labels({
  manual: N('Made by hand'),
  daily: N('Daily'),
  'before-restore': N('Before a restore'),
  'before-upgrade': N('Before an upgrade'),
  'before-import': N('Before a move-over'),
});

// Which Bookend made what's in a backup. One made before an upgrade holds the
// older Bookend's database; 0.9.0 and older never recorded their version.
export function madeBy(backup) {
  if (backup.version) return `Bookend ${backup.version}`;
  if (backup.schema_version != null) return t('Database version {version}', { version: backup.schema_version });
  return 'Bookend';
}

export function kindLabel(backup) {
  if (backup.kind === 'before-upgrade' && backup.upgrading_to) return t('Before the upgrade to {version}', { version: backup.upgrading_to });
  return KINDS[backup.kind] || backup.kind;
}
const PRIVATE = N('Contains your keys, keep private.');

export function when(iso) {
  if (!iso) return t('Not yet');
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(dateLocale());
}

function checkedAt(seconds) {
  return seconds ? new Date(seconds * 1000).toLocaleString(dateLocale()) : t('Not yet');
}

// "Restore": the warning, then Cancel or Restore. A fresh backup is always made first.
function RestoreAsk({ title, busy, onYes, onNo }) {
  return (
    <ConfirmDialog title={title} action={t('Restore')} busy={busy} onConfirm={onYes} onCancel={onNo}>
      {t('Everything Bookend keeps goes back to how it was then: people’s settings, collections, reports, comic places, matching and the saved keys. Books and listening progress stay in {name} and aren’t touched. Bookend backs up how things are now first, so you can go back.', { name: 'Audiobookshelf' })}
    </ConfirmDialog>
  );
}

function Restored({ done }) {
  return (
    <div role="status" className="rounded-sm border border-emerald-900 p-3 text-sm">
      <p>
        {t('Restored the backup from {then}. How things were just before is kept as a backup made {before}.', {
          then: when(done.restored.created),
          before: when(done.before.created),
        })}
      </p>
      <button type="button" className="btn mt-2" onClick={() => window.location.reload()}>{t('Reload Bookend')}</button>
    </div>
  );
}

// One backup in the list: when, how big, which Bookend, and what can be done with it.
function BackupRow({ backup, busy, onRestore, onDelete }) {
  const [asking, setAsking] = useState(null); // 'restore' | 'delete'
  const label = when(backup.created);
  return (
    <li className="space-y-2 border-t border-zinc-800 py-3 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 text-sm">
          <p className="font-medium">{label}</p>
          <p className="text-zinc-400">
            {formatSize(backup.size)} · {madeBy(backup)} · {kindLabel(backup)}
          </p>
        </div>
        {!asking && (
          <div className="flex flex-wrap gap-2">
            <a className="btn-quiet" href={withBase(`/api/admin/backups/${encodeURIComponent(backup.name)}`)} download={backup.name}
              aria-label={t('Download the backup from {when}', { when: label })}>
              {t('Download')}
            </a>
            <button type="button" className="btn-quiet" disabled={busy} onClick={() => setAsking('restore')}
              aria-label={t('Restore the backup from {when}', { when: label })}>
              {t('Restore')}
            </button>
            <button type="button" className="btn-quiet text-red-400" disabled={busy} onClick={() => setAsking('delete')}
              aria-label={t('Delete the backup from {when}', { when: label })}>
              {t('Delete')}
            </button>
          </div>
        )}
      </div>
      {asking === 'restore' && (
        <RestoreAsk title={t('Restore the backup from {when}?', { when: label })} busy={busy}
          onYes={() => onRestore(backup).finally(() => setAsking(null))} onNo={() => setAsking(null)} />
      )}
      {asking === 'delete' && (
        <ConfirmDialog title={t('Delete the backup from {when}?', { when: label })} action={t('Delete')} busy={busy}
          onConfirm={() => onDelete(backup).finally(() => setAsking(null))} onCancel={() => setAsking(null)}>
          {t('It can’t be brought back.')}
        </ConfirmDialog>
      )}
    </li>
  );
}

function ScheduleCard({ settings, keepMost, onSaved }) {
  const [editing, setEditing] = useState(false);
  const [daily, setDaily] = useState(settings.daily);
  const [keep, setKeep] = useState(String(settings.keep));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const first = useFocusOnEdit(editing);

  const open = () => {
    setDaily(settings.daily);
    setKeep(String(settings.keep));
    setError(null);
    setEditing(true);
  };
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSaved(await api('/admin/backups/settings', { method: 'PUT', body: { daily, keep: Number(keep) } }));
      setEditing(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card labelledBy="backup-schedule">
      <CardHead id="backup-schedule" title={t('Daily backup')} pill={settings.daily ? t('On') : t('Off')}
        tone={settings.daily ? 'good' : 'quiet'} onEdit={!editing && open}>
        {t('Bookend backs itself up once a day and keeps the newest few. Backups made by hand stay until you delete them.')}
      </CardHead>
      <CardBody>
        {!editing ? (
          <SavedList label={t('Daily backup, saved')} rows={[
            [t('Daily backup'), settings.daily ? t('On') : t('Off')],
            [t('Keep'), t('The newest {n}', { n: settings.keep })],
          ]} />
        ) : (
          <form className="space-y-3" onSubmit={save}>
            <label className="flex items-center gap-2 text-sm">
              <input ref={first} type="checkbox" checked={daily} onChange={(e) => setDaily(e.target.checked)} />
              {t('Back up every day')}
            </label>
            <div>
              <label htmlFor="backup-keep" className="block text-sm text-zinc-300">{t('How many daily backups to keep')}</label>
              <input id="backup-keep" className="field w-24" type="number" min="1" max={keepMost} inputMode="numeric"
                value={keep} onChange={(e) => setKeep(e.target.value)} />
            </div>
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="btn" disabled={busy}>{t('Save')}</button>
              <button type="button" className="btn-quiet" disabled={busy} onClick={() => setEditing(false)}>{t('Cancel')}</button>
            </div>
          </form>
        )}
      </CardBody>
    </Card>
  );
}

function UploadCard({ onRestored }) {
  const [file, setFile] = useState(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const input = useRef(null);

  const restore = async () => {
    setBusy(true);
    setError(null);
    try {
      const done = await api('/admin/backups-upload/restore?confirm=restore', { method: 'POST', file, timeout: 600_000 });
      setFile(null);
      if (input.current) input.current.value = '';
      onRestored(done);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
      setAsking(false);
    }
  };

  return (
    <Card labelledBy="backup-upload">
      <CardHead id="backup-upload" title={t('Restore from a file')}>
        {t('A backup you downloaded before, from this server or another Bookend. It’s checked before anything changes.')}
      </CardHead>
      <CardBody>
        <div>
          <label htmlFor="backup-file" className="block text-sm text-zinc-300">{t('Backup file (.zip)')}</label>
          <input id="backup-file" ref={input} type="file" accept=".zip,application/zip" className="mt-1 block text-sm"
            onChange={(e) => { setFile(e.target.files?.[0] || null); setAsking(false); setError(null); }} />
        </div>
        {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        {asking ? (
          <RestoreAsk title={file ? t('Restore {file}?', { file: file.name }) : t('Restore this file?')} busy={busy}
            onYes={restore} onNo={() => setAsking(false)} />
        ) : (
          <div>
            <button type="button" className="btn" disabled={!file || busy} onClick={() => setAsking(true)}>{t('Restore this file')}</button>
          </div>
        )}
      </CardBody>
    </Card>
  );
}

function UpdatesCard() {
  const [info, setInfo] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/admin/updates').then(setInfo).catch((e) => setError(e.message));
  }, []);

  const run = async (work) => {
    setBusy(true);
    setError(null);
    try {
      setInfo(await work());
      window.dispatchEvent(new Event(UPDATES_CHANGED));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const link = 'text-sky-400 hover:underline';
  const latest = !info ? null
    : info.newer ? <Link className={link} to="/system/updates">{t('Bookend {version} is out: what’s new', { version: info.latest })}</Link>
    : info.latest ? t('You have the newest ({version})', { version: info.latest })
    : t('No answer yet');
  return (
    <Card labelledBy="updates">
      <CardHead id="updates" title={t('New versions')} pill={info && (info.enabled ? t('On') : t('Off'))}
        tone={info && info.enabled ? 'good' : 'quiet'}>
        {t('Once a day Bookend asks {name} for its newest release, sending nothing about you or this server. Test versions are never offered.', { name: 'GitHub' })}
      </CardHead>
      <CardBody>
        {!info && !error && <Loading shape="cards" />}
        {info && (
          <SavedList label={t('New versions, saved')} rows={[
            [t('This Bookend'), info.running],
            info.enabled && [t('Newest'), latest],
            info.enabled && [t('Last asked'), checkedAt(info.checked_at)],
            [t('Change notes'), <Link key="n" className={link} to="/system/updates">{t('System › Updates')}</Link>],
            [t('All releases'), <a key="r" className={link} href={info.releases_url} target="_blank" rel="noreferrer">{t('On {name}', { name: 'GitHub' })}</a>],
          ]} />
        )}
        {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        {info && (
          <div className="flex flex-wrap gap-2">
            {info.enabled && (
              <button type="button" className="btn-quiet" disabled={busy}
                onClick={() => run(() => api('/admin/updates/check', { method: 'POST' }))}>
                {t('Check now')}
              </button>
            )}
            <button type="button" className="btn-quiet" disabled={busy}
              onClick={() => run(() => api('/admin/updates', { method: 'PUT', body: { enabled: !info.enabled } }))}>
              {info.enabled ? t('Turn the check off') : t('Turn the check on')}
            </button>
          </div>
        )}
      </CardBody>
    </Card>
  );
}

export default function Backups() {
  const [data, setData] = useState(null);
  const toast = useToast();
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [restored, setRestored] = useState(null);

  const load = () => api('/admin/backups').then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const run = async (work) => {
    setBusy(true);
    setError(null);
    try {
      return await work();
    } catch (e) {
      setError(e.message);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const backUp = () => run(async () => {
    setData(await api('/admin/backups', { method: 'POST' }));
    toast(t('Backup made'));
  });
  const remove = (b) => run(async () => {
    setData(await api(`/admin/backups/${encodeURIComponent(b.name)}`, { method: 'DELETE' }));
    toast(t('Backup deleted'));
  });
  const afterRestore = (done) => {
    setRestored(done);
    load();
  };
  const restore = (b) => run(async () => {
    afterRestore(await api(`/admin/backups/${encodeURIComponent(b.name)}/restore`, {
      method: 'POST', body: { confirm: 'restore' }, timeout: 600_000,
    }));
  });

  if (!data) {
    return error ? <Problem error={error} /> : <Loading shape="cards" />;
  }
  const newest = data.backups[0];
  return (
    <CardGrid>
      <Card labelledBy="backups">
        <CardHead id="backups" title={t('Backups')} pill={t(PRIVATE)} tone="bad">
          {t('Everything Bookend keeps for everyone: accounts’ settings, collections, reports, comic places, matching and the saved keys. Never the books, audio or comics. Keep downloaded backups somewhere private.')}
        </CardHead>
        <CardBody>
          {restored && <Restored done={restored} />}
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className="btn" disabled={busy} onClick={backUp}>{t('Back up now')}</button>
            <span className="text-sm text-zinc-400">{t('Last backup: {when}', { when: newest ? when(newest.created) : t('None yet') })}</span>
          </div>
          {data.backups.length ? (
            <ul aria-label={t('Backups')} className="rounded-md bg-zinc-950/60 p-3 light:bg-zinc-900">
              {data.backups.map((b) => (
                <BackupRow key={b.name} backup={b} busy={busy} onRestore={restore} onDelete={remove} />
              ))}
            </ul>
          ) : (
            <p className="text-sm text-zinc-400">{t('No backups yet.')}</p>
          )}
        </CardBody>
      </Card>
      <ScheduleCard settings={data.settings} keepMost={data.keep_most}
        onSaved={(d) => setData(d)} />
      <UploadCard onRestored={afterRestore} />
      <UpdatesCard />
    </CardGrid>
  );
}
