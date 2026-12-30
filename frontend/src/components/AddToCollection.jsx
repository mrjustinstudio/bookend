import { useCallback, useEffect, useState } from 'react';
import { api } from '../api.js';
import { t } from '../i18n.js';
import { Loading } from './States.jsx';

function Choices({ legend, rows, busy, onToggle }) {
  if (!rows || rows.length === 0) return null;
  return (
    <fieldset className="space-y-1">
      <legend className="font-medium">{legend}</legend>
      {rows.map((c) => (
        <label key={c.id} className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" className="check" checked={c.has} disabled={busy} onChange={() => onToggle(c)} />
          {c.name}
        </label>
      ))}
    </fieldset>
  );
}

function NewOne({ label, placeholder, busy, onMake }) {
  const [name, setName] = useState('');
  const make = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    if (await onMake(name.trim())) setName('');
  };
  return (
    <form className="flex flex-wrap items-end gap-2" onSubmit={make} noValidate>
      <label className="space-y-1 text-sm">
        <span className="block text-zinc-400">{label}</span>
        <input className="field" maxLength={100} value={name} placeholder={placeholder} onChange={(e) => setName(e.target.value)} />
      </label>
      <button className="btn-quiet" disabled={busy || !name.trim()}>{t('Make it with this book')}</button>
    </form>
  );
}

// Tick the collections a book (or comic series: source "kavita") belongs in:
// the person's own, and for admins the shared ones (automatic ones fill
// themselves, so they aren't here).
export default function AddToCollection({ itemId, source = 'abs', onClose }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [note, setNote] = useState(null);

  const load = useCallback(
    () =>
      api(`/items/${itemId}/collections?source=${source}`)
        .then(setData)
        .catch((e) => setError(e.message)),
    [itemId, source],
  );

  useEffect(() => {
    load();
  }, [load]);

  const run = async (work, done) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await work();
      await load();
      setNote(done);
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const toggleMine = (c) =>
    run(
      () =>
        c.has
          ? api(`/collections/mine/${c.id}/items/${source}/${itemId}`, { method: 'DELETE' })
          : api(`/collections/mine/${c.id}/items`, { method: 'POST', body: { id: itemId, source } }),
      c.has ? t('Taken out of {name}.', { name: c.name }) : t('Added to {name}.', { name: c.name }),
    );
  const toggleShared = (c) =>
    run(
      () =>
        c.has
          ? api(`/collections/shared/${c.id}/items/${itemId}`, { method: 'DELETE' })
          : api(`/collections/shared/${c.id}/items`, { method: 'POST', body: { item_id: itemId } }),
      c.has ? t('Taken out of {name}.', { name: c.name }) : t('Added to {name}.', { name: c.name }),
    );

  return (
    <section className="card max-w-xl space-y-4" aria-label={t('Add to a collection')}>
      {!data && !error && <Loading shape="lines" />}
      {data && (
        <>
          <Choices legend={t('Your collections (only you see them)')} rows={data.mine} busy={busy} onToggle={toggleMine} />
          <NewOne label={t('A new collection of yours')} placeholder={t('Bedtime stories')} busy={busy}
            onMake={(name) =>
              run(() => api('/collections/mine', { method: 'POST', body: { name, items: [{ id: itemId, source }] } }),
                t('Made {name}.', { name }))} />
          {data.shared && (
            <div className="space-y-4 border-t border-zinc-800 pt-3">
              <Choices legend={t('Shared collections (everyone sees them)')} rows={data.shared} busy={busy} onToggle={toggleShared} />
              <NewOne label={t('A new shared collection')} placeholder={t('Award winners')} busy={busy}
                onMake={(name) =>
                  run(() => api('/collections/shared', { method: 'POST', body: { name, items: [itemId] } }), t('Made {name}.', { name }))} />
            </div>
          )}
        </>
      )}
      {note && <p role="status" className="text-sm text-emerald-400">{note}</p>}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {onClose && <button type="button" className="btn-quiet" onClick={onClose}>{t('Close')}</button>}
    </section>
  );
}
