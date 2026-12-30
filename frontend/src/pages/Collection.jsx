import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { api } from '../api.js';
import { t, tp } from '../i18n.js';
import { BookGrid, Cover, cardPath } from '../components/BookCard.jsx';
import { Loading, Problem } from '../components/States.jsx';
import ConfirmDialog from '../components/Confirm.jsx';

function source(item) {
  return item.source || 'abs';
}

// The order to send: shared collections take each book's id (Bookend adds
// its other copies); personal ones every copy they hold, book by book.
function orderOf(kind, items) {
  if (kind === 'shared') return items.map((b) => b.id);
  return items.flatMap((b) =>
    (b.versions && b.versions.length ? b.versions : [b]).map((v) => ({ id: v.id, source: v.source || source(b) })),
  );
}

function Editor({ kind, data, onChanged, onDeleted }) {
  const [form, setForm] = useState({ name: data.name, description: data.description || '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [sure, setSure] = useState(false);
  const base = `/collections/${kind}/${data.id}`;

  const run = async (work) => {
    setBusy(true);
    setError(null);
    try {
      await work();
      await onChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const save = (e) => {
    e.preventDefault();
    if (!form.name.trim()) return;
    run(() => api(base, { method: 'PATCH', body: { name: form.name.trim(), description: form.description } }));
  };
  const move = (n, by) => {
    const items = [...data.items];
    const [b] = items.splice(n, 1);
    items.splice(n + by, 0, b);
    run(() => api(base, { method: 'PATCH', body: { order: orderOf(kind, items) } }));
  };
  const remove = (b) =>
    run(() =>
      api(kind === 'shared' ? `${base}/items/${b.id}` : `${base}/items/${source(b)}/${b.id}`, { method: 'DELETE' }),
    );
  const drop = async () => {
    setBusy(true);
    try {
      await api(base, { method: 'DELETE' });
      onDeleted();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  return (
    <section className="card space-y-4" aria-label={t('Change this collection')}>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={save} noValidate>
        <label className="space-y-1 text-sm">
          <span className="block text-zinc-400">{t('Name')}</span>
          <input className="field" maxLength={100} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </label>
        <label className="space-y-1 text-sm sm:col-span-2">
          <span className="block text-zinc-400">{t('About it (optional)')}</span>
          <textarea className="field min-h-16" maxLength={2000} value={form.description}
            onChange={(e) => setForm({ ...form, description: e.target.value })} />
        </label>
        <div className="sm:col-span-2">
          <button className="btn" disabled={busy || !form.name.trim()}>{t('Save')}</button>
        </div>
      </form>
      {data.items.length > 0 && (
        <ol className="space-y-1" aria-label={t('Books in order')}>
          {data.items.map((b, n) => (
            <li key={`${source(b)}-${b.id}`} className="flex items-center gap-3">
              <span className="w-6 shrink-0 text-right text-xs text-zinc-500">{n + 1}</span>
              <div className="w-10 shrink-0"><Cover src={b.cover} title="" width={100} /></div>
              <Link className="min-w-0 flex-1 truncate text-sm hover:text-sky-400" to={cardPath(b)}>{b.title}</Link>
              <button type="button" className="btn-quiet px-2" disabled={busy || n === 0} onClick={() => move(n, -1)}
                aria-label={t('Move {title} up', { title: b.title })}>↑</button>
              <button type="button" className="btn-quiet px-2" disabled={busy || n === data.items.length - 1}
                onClick={() => move(n, 1)} aria-label={t('Move {title} down', { title: b.title })}>↓</button>
              <button type="button" className="btn-quiet px-2" disabled={busy} onClick={() => remove(b)}
                aria-label={t('Take {title} out', { title: b.title })}>{t('Take out')}</button>
            </li>
          ))}
        </ol>
      )}
      <div className="flex flex-wrap items-center gap-2 border-t border-zinc-800 pt-3">
        <button type="button" className="btn-quiet" onClick={() => setSure(true)}>{t('Delete this collection')}</button>
        {sure && (
          <ConfirmDialog title={t('Delete this collection?')} action={t('Delete')} busy={busy}
            onConfirm={() => drop().finally(() => setSure(false))} onCancel={() => setSure(false)}>
            {kind === 'shared' ? t('It goes for everyone. The books stay in the library.') : t('The books stay in the library.')}
          </ConfirmDialog>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
    </section>
  );
}

// One collection: its books in order. Its owner (or, for shared ones, an
// admin) can rename it, reorder it, take books out or delete it.
export default function Collection({ user }) {
  const { kind, id } = useParams();
  return <CollectionView key={`${kind}-${id}`} kind={kind} id={id} user={user} />;
}

function CollectionView({ kind, id, user }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const navigate = useNavigate();
  const path = kind === 'comics' ? `/comics/collections/${id}` : `/collections/${kind}/${id}`;

  const load = useCallback(
    () =>
      api(path)
        .then((d) => {
          setData(d);
          setError(null);
        })
        .catch((e) => setError(e.message)),
    [path],
  );

  useEffect(() => {
    load();
  }, [load]);

  if (error) return <Problem error={error} />;
  if (!data) return <Loading shape="books" />;
  const canEdit = kind === 'mine' || (kind === 'shared' && user && user.is_admin && !data.rule);
  return (
    <div className="space-y-4">
      <p className="text-sm"><Link className="text-zinc-400 hover:text-sky-400" to="/collections">{t('Collections')}</Link></p>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold">{data.name}</h1>
          <p className="text-sm text-zinc-400">
            {tp(data.items.length, '{n} book', '{n} books')}
            {kind === 'mine' && ` · ${t('Only you see this')}`}
            {data.rule ? ` · ${t('Automatic: it keeps itself up to date')}` : ''}
          </p>
        </div>
        {canEdit && (
          <button className="btn-quiet" aria-expanded={editing} onClick={() => setEditing(!editing)}>
            {editing ? t('Done') : t('Change')}
          </button>
        )}
        {data.rule && user && user.is_admin && <Link className="btn-quiet" to="/collections/automatic">{t('Change the rule')}</Link>}
        {(kind === 'shared' || kind === 'mine') && (
          <div className="flex flex-wrap gap-2">
            <Link className="btn-quiet" to={`/cover/${kind}/${id}`}>{t('Choose a picture')}</Link>
            {data.items.length > 1 && <Link className="btn-quiet" to={`/cover-set/collections/${kind}/${id}`}>{t('Use a cover set')}</Link>}
          </div>
        )}
      </div>
      {data.description && <p className="max-w-3xl whitespace-pre-line text-sm text-zinc-300">{data.description}</p>}
      {editing && (
        <Editor kind={kind} data={data} onChanged={load} onDeleted={() => navigate('/collections')} />
      )}
      {data.items.length === 0 ? (
        <p className="text-sm text-zinc-400">{t('No books in it yet. Add them from a book’s page: Add to a collection.')}</p>
      ) : (
        <BookGrid books={data.items} />
      )}
    </div>
  );
}
