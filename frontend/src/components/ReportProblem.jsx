import { useEffect, useState } from 'react';
import { api } from '../api.js';

export const REPORT_KINDS = [
  { value: 'missing_cover', label: 'Missing cover' },
  { value: 'wrong_cover', label: 'Wrong cover' },
  { value: 'wrong_details', label: 'Wrong details' },
  { value: 'other', label: 'Something else' },
];

const STATUS = { open: 'Reported, waiting for an admin', fixed: 'Fixed', done: 'Closed by an admin' };

// "Report a problem" with a book's cover or details: the admins see it on
// their Reports page. Shows where this person's earlier reports stand.
export default function ReportProblem({ itemId, onClose }) {
  const [kind, setKind] = useState('');
  const [note, setNote] = useState('');
  const [mine, setMine] = useState([]);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    api(`/items/${itemId}/reports`)
      .then((r) => setMine(Array.isArray(r) ? r : []))
      .catch(() => setMine([]));
  }, [itemId]);

  const send = async (e) => {
    e.preventDefault();
    if (!kind) {
      setError('Pick what is wrong first.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const r = await api(`/items/${itemId}/reports`, { method: 'POST', body: { kind, note } });
      setMine((now) => [r, ...now.filter((m) => m.id !== r.id)]);
      setSent(true);
      setKind('');
      setNote('');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card max-w-xl space-y-3" onSubmit={send} noValidate aria-label="Report a problem">
      <fieldset className="space-y-1">
        <legend className="font-medium">What's wrong?</legend>
        {REPORT_KINDS.map((k) => (
          <label key={k.value} className="flex min-h-11 items-center gap-2 text-sm">
            <input type="radio" name="report-kind" className="check" value={k.value} checked={kind === k.value}
              onChange={() => setKind(k.value)} />
            {k.label}
          </label>
        ))}
      </fieldset>
      <label className="block space-y-1 text-sm">
        <span className="text-zinc-400">A note for the admins (optional)</span>
        <textarea className="field min-h-20" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {sent && <p role="status" className="text-sm text-emerald-400">Sent. An admin will look at it.</p>}
      <div className="flex flex-wrap gap-2">
        <button className="btn" disabled={busy}>{busy ? 'Sending…' : 'Send'}</button>
        {onClose && <button type="button" className="btn-quiet" onClick={onClose}>Close</button>}
      </div>
      {mine.length > 0 && (
        <div className="space-y-1 border-t border-zinc-800 pt-3 text-sm">
          <p className="text-zinc-400">Your reports about this book</p>
          <ul className="space-y-1">
            {mine.map((m) => (
              <li key={m.id} className="flex justify-between gap-4">
                <span>{m.kind_label}</span>
                <span className={m.status === 'fixed' ? 'text-emerald-400' : 'text-zinc-400'}>{STATUS[m.status] || m.status}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </form>
  );
}
