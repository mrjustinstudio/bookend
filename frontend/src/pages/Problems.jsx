import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import { Loading, Problem } from '../components/States.jsx';
import { dateLocale, t, tp } from '../i18n.js';

// Tells the menu's count to look again.
import { PROBLEMS_CHANGED } from '../events.js';

export { PROBLEMS_CHANGED };

function when(seconds) {
  if (!seconds) return '';
  return new Date(seconds * 1000).toLocaleDateString(dateLocale(), { month: 'short', day: 'numeric' });
}

// Admins: Problems, what people reported about books' covers and details
// (Report a problem on a book's page). Fix opens the book; Fixed and Done
// close the report (the person sees which).
export default function Problems() {
  const [show, setShow] = useState('open');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    api(`/admin/reports?show=${show}`)
      .then((r) => {
        setData(r);
        setError(null);
      })
      .catch((e) => setError(e));
  }, [show]);

  useEffect(() => {
    load();
  }, [load]);

  const mark = async (id, status) => {
    try {
      await api(`/admin/reports/${id}`, { method: 'PATCH', body: { status } });
      window.dispatchEvent(new Event(PROBLEMS_CHANGED));
      load();
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl space-y-4">
      <h1 className="text-xl font-semibold">{t('Problems')}</h1>
      <div className="flex items-center gap-2">
        <select className="field w-auto" aria-label={t('Show')} value={show} onChange={(e) => setShow(e.target.value)}>
          <option value="open">{t('Open')}</option>
          <option value="all">{t('All')}</option>
        </select>
        {data && <span className="text-sm text-zinc-400">{tp(data.open, '{n} open', '{n} open')}</span>}
      </div>
      {error && <Problem error={error} />}
      {!data && !error && <Loading shape="cards" />}
      {data && data.items.length === 0 && <p className="text-sm text-zinc-400">{t('No problems reported.')}</p>}
      {data && data.items.length > 0 && (
        <ul className="space-y-2">
          {data.items.map((r) => (
            <li key={r.id} className="card space-y-1">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <Link className="font-medium hover:text-sky-400" to={`/book/${r.item_id}`}>{r.title}</Link>
                <span className="text-xs text-zinc-500">{r.who} · {when(r.created_at)}</span>
              </div>
              <p className="text-sm text-sky-400">{r.kind_label}{r.status !== 'open' ? ` · ${r.status === 'fixed' ? t('Fixed') : t('Done')}` : ''}</p>
              {r.note && <p className="whitespace-pre-line text-sm text-zinc-300">{r.note}</p>}
              <div className="flex flex-wrap gap-2 pt-1">
                <Link className="btn-quiet" to={`/book/${r.item_id}?fix=1`}>{t('Fix')}</Link>
                {r.status === 'open' ? (
                  <>
                    <button className="btn-quiet" onClick={() => mark(r.id, 'fixed')}>{t('Mark fixed')}</button>
                    <button className="btn-quiet" onClick={() => mark(r.id, 'done')}>{t('Done, no change')}</button>
                  </>
                ) : (
                  <button className="btn-quiet" onClick={() => mark(r.id, 'open')}>{t('Open again')}</button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
