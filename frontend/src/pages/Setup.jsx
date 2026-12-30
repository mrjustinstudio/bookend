import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import { N, t, tp } from '../i18n.js';
import { Pill } from '../components/SettingsCards.jsx';
import { Loading, Problem, useToast } from '../components/States.jsx';
import { SETUP_CHANGED } from '../events.js';

// The setup checklist (DESIGN-RULES A6): one step per card on the Connections
// page, in the order an admin needs them. Each step opens its card, and every
// step but the Audiobookshelf key can be skipped. A brand-new Bookend opens
// this page once by itself; after that the "Setup not finished" strip at the
// top of each page leads here until every step is done, skipped or hidden.

export { SETUP_CHANGED };

const STATES = {
  done: [N('Done'), 'good'],
  broken: [N('Not working'), 'bad'],
  skipped: [N('Skipped'), 'quiet'],
  todo: [N('To do'), 'quiet'],
};

function Step({ step, number, busy, onSkip }) {
  const [label, tone] = STATES[step.state] || STATES.todo;
  const titleId = `setup-${step.id}`;
  return (
    <li className="card flex flex-wrap items-center gap-x-4 gap-y-2" aria-labelledby={titleId}>
      <span aria-hidden="true" className="flex size-8 shrink-0 items-center justify-center rounded-full bg-zinc-800 text-sm text-zinc-300">
        {number}
      </span>
      <div className="min-w-0 flex-1 basis-60">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id={titleId} className="font-medium">{step.title}</h2>
          <Pill tone={tone}>{t(label)}</Pill>
          {step.optional && <span className="text-xs text-zinc-500">{t('Optional')}</span>}
        </div>
        <p className="text-sm text-zinc-400">{step.why}</p>
      </div>
      {step.state !== 'done' && (
        <div className="flex flex-wrap gap-2">
          <Link className="btn" to={`/connections#connect-${step.id}`}>
            {step.state === 'broken' ? t('Fix it') : t('Set it up')}
          </Link>
          {step.optional && step.state === 'todo' && (
            <button type="button" className="btn-quiet" disabled={busy} onClick={() => onSkip(step, true)}
              aria-label={t('Skip {name}', { name: step.title })}>
              {t('Skip')}
            </button>
          )}
          {step.state === 'skipped' && (
            <button type="button" className="btn-quiet" disabled={busy} onClick={() => onSkip(step, false)}
              aria-label={t('Don’t skip {name}', { name: step.title })}>
              {t('Don’t skip')}
            </button>
          )}
        </div>
      )}
    </li>
  );
}

export default function Setup() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    api('/admin/setup').then(setData).catch((e) => setError(e));
    // Opened once: a new Bookend stops bringing admins here by itself.
    api('/admin/setup/seen', { method: 'POST' }).catch(() => {});
  }, []);

  const change = async (path, body, done) => {
    setBusy(true);
    try {
      setData(await api(path, { method: 'POST', body }));
      window.dispatchEvent(new Event(SETUP_CHANGED));
      if (done) toast(done);
    } catch (e) {
      toast(e.message, { error: true });
    } finally {
      setBusy(false);
    }
  };

  if (!data) return error ? <Problem error={error} /> : <Loading shape="lines" count={6} label={t('Loading the setup checklist')} />;
  return (
    <div className="space-y-4">
      <p className="text-sm text-zinc-400">
        {t('Each step connects Bookend to one of your other apps. Skip the ones you don’t use. Everything here is also on {page}, any time.', {
          page: <Link className="text-sky-400 underline underline-offset-2" to="/connections">{t('Connections')}</Link>,
        })}
      </p>
      <ol className="space-y-3">
        {data.steps.map((step, i) => (
          <Step key={step.id} step={step} number={i + 1} busy={busy}
            onSkip={(s, skipped) => change('/admin/setup/skip', { step: s.id, skipped }, skipped ? t('Skipped {name}', { name: s.title }) : null)} />
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-3">
        <p role="status" className="text-sm text-zinc-300">
          {data.left === 0 ? t('Setup is finished.') : tp(data.left, '{n} step left.', '{n} steps left.')}
        </p>
        {data.left > 0 && (data.hidden ? (
          <button type="button" className="btn-quiet" disabled={busy}
            onClick={() => change('/admin/setup/hidden', { on: false }, t('The reminder is back'))}>
            {t('Show the reminder again')}
          </button>
        ) : (
          <button type="button" className="btn-quiet" disabled={busy}
            onClick={() => change('/admin/setup/hidden', { on: true }, t('Reminder hidden. This list stays on Connections.'))}>
            {t('Hide the reminder')}
          </button>
        ))}
      </div>
    </div>
  );
}
