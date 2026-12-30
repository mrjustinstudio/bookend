import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { dayAndTime, shortDate } from '../format.js';
import { N, t } from '../i18n.js';
import { Card, CardBody, CardHead, SavedList } from '../components/SettingsCards.jsx';
import { Empty, Loading, Problem, useToast } from '../components/States.jsx';
import { SystemTabs } from './Status.jsx';

// System > Updates (DESIGN-RULES A7): which Bookend this is, what each newer
// release changed (its notes from GitHub, read here), and how to update.
// Bookend never updates itself: the server's owner pulls the new image.

// Sent after a check or a change, so the count beside System catches up.
import { UPDATES_CHANGED } from '../events.js';

export { UPDATES_CHANGED };

// Release notes are written in Markdown. They're shown as plain text with
// headings and lists, never as HTML from outside.
function plain(text) {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/(\*{1,3}|`)([^*`]+)\1/g, '$2');
}

export function Notes({ text }) {
  const blocks = [];
  let list = null;
  let para = [];
  const endPara = () => {
    if (para.length) blocks.push({ kind: 'p', text: para.join(' ') });
    para = [];
  };
  for (const raw of (text || '').split(/\r?\n/)) {
    const line = raw.trim();
    const item = line.match(/^[-*+]\s+(.*)$/);
    const heading = line.match(/^#{1,6}\s+(.*)$/);
    if (item) {
      endPara();
      if (!list) {
        list = { kind: 'ul', items: [] };
        blocks.push(list);
      }
      list.items.push(item[1]);
      continue;
    }
    list = null;
    if (heading) {
      endPara();
      blocks.push({ kind: 'h', text: heading[1] });
    } else if (!line) {
      endPara();
    } else {
      para.push(line);
    }
  }
  endPara();
  if (!blocks.length) return <p className="text-sm text-zinc-400">{t('No notes for this one.')}</p>;
  return (
    <div className="space-y-2 text-sm text-zinc-300">
      {blocks.map((b, i) => {
        if (b.kind === 'h') return <p key={i} className="font-medium text-zinc-100">{plain(b.text)}</p>;
        if (b.kind === 'ul') {
          return (
            <ul key={i} className="list-disc space-y-1 pl-5">
              {b.items.map((item, j) => <li key={j}>{plain(item)}</li>)}
            </ul>
          );
        }
        return <p key={i}>{plain(b.text)}</p>;
      })}
    </div>
  );
}

function Release({ release }) {
  const date = shortDate(release.published_at);
  return (
    <li className="space-y-2 border-t border-zinc-800 py-4 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="font-medium text-zinc-100">Bookend {release.version}</h3>
        {date && <span className="text-sm text-zinc-400">{date}</span>}
        {release.current && (
          <span className="rounded-full border border-emerald-500 px-2 py-0.5 text-xs text-emerald-400">{t('You’re on this one')}</span>
        )}
        {release.newer && (
          <span className="rounded-full border border-sky-500 px-2 py-0.5 text-xs text-sky-400">{t('Newer')}</span>
        )}
        <a className="ml-auto text-sm text-sky-400 hover:underline" href={release.url} target="_blank" rel="noreferrer">
          {t('On {site}', { site: 'GitHub' })}
        </a>
      </div>
      <Notes text={release.notes} />
    </li>
  );
}

// The words are shown with t(words, { app, file }); the commands stay as they are.
const STEPS = [
  [N('On the server, open a terminal in the folder with {app}’s {file}, and download the new image:'), 'docker compose pull'],
  [N('Start {app} again on it:'), 'docker compose up -d'],
];

function HowToUpdate() {
  return (
    <Card labelledBy="how-to-update">
      <CardHead id="how-to-update" title={t('How to update')}>
        {t('{app} never updates itself. Whoever runs the server pulls the new version, and {app} backs up its database before upgrading it.', { app: 'Bookend' })}
      </CardHead>
      <CardBody>
        <ol className="list-decimal space-y-3 pl-5 text-sm text-zinc-300">
          {STEPS.map(([words, command]) => (
            <li key={command} className="space-y-1">
              <p>{t(words, { app: 'Bookend', file: 'docker-compose.yml' })}</p>
              <pre className="overflow-x-auto rounded-md border border-zinc-800 bg-zinc-900 px-3 py-2 font-mono text-xs text-zinc-100">{command}</pre>
            </li>
          ))}
          <li>
            {t('Open {app}. If the new version changes the database, Admin › Backups lists the backup {app} made first, as “Before the upgrade to” the new version.', { app: 'Bookend' })}
          </li>
        </ol>
        <p className="text-sm text-zinc-400">
          {t('With {one}, {two} or {three}: pull the new image, then recreate the container with the same settings.', { one: 'Container Manager', two: 'Portainer', three: 'Unraid' })}
        </p>
      </CardBody>
    </Card>
  );
}

export default function Updates() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    api('/admin/updates/releases').then(setData).catch((e) => setError(e));
  }, []);

  const run = async (work, done) => {
    setBusy(true);
    try {
      await work();
      setData(await api('/admin/updates/releases'));
      window.dispatchEvent(new Event(UPDATES_CHANGED));
      if (done) toast(done);
    } catch (e) {
      toast(e.message, { error: true });
    } finally {
      setBusy(false);
    }
  };

  if (error) return (<div className="max-w-4xl space-y-4"><SystemTabs page={t('Updates')} /><Problem error={error} /></div>);
  if (!data) return (<div className="max-w-4xl space-y-4"><SystemTabs page={t('Updates')} /><Loading shape="cards" /></div>);
  const newest = data.newer
    ? t('{app} {version} is out', { app: 'Bookend', version: data.latest })
    : data.latest ? t('You have the newest') : t('No answer from {site} yet', { site: 'GitHub' });
  return (
    <div className="max-w-4xl space-y-4">
      <SystemTabs page={t('Updates')} />
      <Card labelledBy="this-bookend">
        <CardHead id="this-bookend" title={t('You’re on {app} {version}', { app: 'Bookend', version: data.running })}
          pill={data.enabled ? t('Check on') : t('Check off')} tone={data.enabled ? 'good' : 'quiet'}>
          {t('Once a day {app} asks {site} for its releases, sending nothing about you or this server. Test versions are never offered.', { app: 'Bookend', site: 'GitHub' })}
        </CardHead>
        <CardBody>
          <SavedList label={t('Updates, saved')} rows={[
            data.enabled && [t('Newest'), newest],
            data.enabled && [t('Last asked'), data.checked_at ? dayAndTime(data.checked_at) : t('Not yet')],
          ]} />
          <div className="flex flex-wrap gap-2">
            {data.enabled && (
              <button type="button" className="btn-quiet" disabled={busy}
                onClick={() => run(() => api('/admin/updates/check', { method: 'POST' }), t('Asked {site}.', { site: 'GitHub' }))}>
                {t('Check now')}
              </button>
            )}
            <button type="button" className="btn-quiet" disabled={busy}
              onClick={() => run(() => api('/admin/updates', { method: 'PUT', body: { enabled: !data.enabled } }),
                data.enabled ? t('The check is off.') : t('The check is on.'))}>
              {data.enabled ? t('Turn the check off') : t('Turn the check on')}
            </button>
          </div>
        </CardBody>
      </Card>
      {data.newer && <HowToUpdate />}
      <section aria-labelledby="versions" className="card space-y-3">
        <h2 id="versions" className="text-lg font-medium">{t('Versions')}</h2>
        {data.releases.length ? (
          <ul aria-label={t('Versions')}>
            {data.releases.map((r) => <Release key={r.version} release={r} />)}
          </ul>
        ) : (
          <Empty action={<a className="btn-quiet" href={data.releases_url} target="_blank" rel="noreferrer">{t('Releases on {site}', { site: 'GitHub' })}</a>}>
            {data.enabled
              ? t('No releases heard of yet. Check now asks {site}.', { site: 'GitHub' })
              : t('Turn the check on to see what each release changed.')}
          </Empty>
        )}
      </section>
      {!data.newer && <HowToUpdate />}
    </div>
  );
}
