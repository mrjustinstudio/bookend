import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';

// Tells the menu's count to look again.
export const REPORTS_CHANGED = 'bookend:reports-changed';

function when(seconds) {
  if (!seconds) return '';
  return new Date(seconds * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

// Admins: what people reported about books' covers and details. Fix opens
// the book; Fixed and Done close the report (the person sees which).
export default function Reports() {
  const [show, setShow] = useState('open');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    api(`/admin/reports?show=${show}`)
      .then((r) => {
        setData(r);
        setError(null);
      })
      .catch((e) => setError(e.message));
  }, [show]);

  useEffect(() => {
    load();
  }, [load]);

  const mark = async (id, status) => {
    try {
      await api(`/admin/reports/${id}`, { method: 'PATCH', body: { status } });
      window.dispatchEvent(new Event(REPORTS_CHANGED));
      load();
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl space-y-4">
      <h2 className="text-xl font-semibold">Reports</h2>
      <div className="flex items-center gap-2">
        <select className="field w-auto" aria-label="Show" value={show} onChange={(e) => setShow(e.target.value)}>
          <option value="open">Open</option>
          <option value="all">All</option>
        </select>
        {data && <span className="text-sm text-zinc-400">{data.open} open</span>}
      </div>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {!data && !error && <p className="text-sm text-zinc-400">Loading…</p>}
      {data && data.items.length === 0 && <p className="text-sm text-zinc-400">Nothing reported.</p>}
      {data && data.items.length > 0 && (
        <ul className="space-y-2">
          {data.items.map((r) => (
            <li key={r.id} className="card space-y-1">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <Link className="font-medium hover:text-sky-400" to={`/book/${r.item_id}`}>{r.title}</Link>
                <span className="text-xs text-zinc-500">{r.who} · {when(r.created_at)}</span>
              </div>
              <p className="text-sm text-sky-400">{r.kind_label}{r.status !== 'open' ? ` · ${r.status === 'fixed' ? 'Fixed' : 'Done'}` : ''}</p>
              {r.note && <p className="whitespace-pre-line text-sm text-zinc-300">{r.note}</p>}
              <div className="flex flex-wrap gap-2 pt-1">
                <Link className="btn-quiet" to={`/book/${r.item_id}?fix=1`}>Fix</Link>
                {r.status === 'open' ? (
                  <>
                    <button className="btn-quiet" onClick={() => mark(r.id, 'fixed')}>Mark fixed</button>
                    <button className="btn-quiet" onClick={() => mark(r.id, 'done')}>Done, no change</button>
                  </>
                ) : (
                  <button className="btn-quiet" onClick={() => mark(r.id, 'open')}>Open again</button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
