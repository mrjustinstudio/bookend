import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router';
import { api } from '../api.js';
import { N, t, tp } from '../i18n.js';
import { BookGrid } from '../components/BookCard.jsx';
import { Loading, Problem } from '../components/States.jsx';
import { Spinner } from '../components/Searching.jsx';

export const SORTS = [
  { value: '', label: N('Usual order') },
  { value: 'title', label: N('Title') },
  { value: 'author', label: N('Author') },
  { value: 'published', label: N('Year published') },
  { value: 'added', label: N('Recently added'), desc: true },
];
const PAGE = 48;

// Every book with one of a book page's details: a narrator, publisher, genre,
// tag, language, year, series or author. One card per book, like All.
export default function Browse() {
  const [params] = useSearchParams();
  const field = params.get('field') || '';
  const value = params.get('value') || '';
  const [sort, setSort] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const pathFor = useCallback(
    (page) => {
      const s = SORTS.find((x) => x.value === sort) || SORTS[0];
      const q = new URLSearchParams({ field, value, page: String(page), limit: String(PAGE) });
      if (s.value) {
        q.set('sort', s.value);
        q.set('desc', String(Boolean(s.desc)));
      }
      return `/browse?${q}`;
    },
    [field, value, sort],
  );

  useEffect(() => {
    let live = true;
    api(pathFor(0))
      .then((r) => live && (setData(r), setError(null)))
      .catch((e) => live && setError(e));
    return () => {
      live = false;
    };
  }, [pathFor]);

  const more = async () => {
    setBusy(true);
    try {
      const r = await api(pathFor(data.page + 1));
      setData((old) => ({ ...r, items: [...old.items, ...r.items] }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm text-zinc-400">{data ? data.label : ''}</p>
          <h1 className="text-xl font-semibold">{value}</h1>
          {data && <p className="text-sm text-zinc-400">{tp(data.total, '{n} book', '{n} books')}</p>}
        </div>
        <label className="space-y-1 text-sm">
          <span className="block text-zinc-400">{t('In order of')}</span>
          <select className="field w-auto" value={sort} onChange={(e) => setSort(e.target.value)}>
            {SORTS.map((s) => <option key={s.value} value={s.value}>{t(s.label)}</option>)}
          </select>
        </label>
      </div>
      {error && <Problem error={error} />}
      {!data && !error && <Loading shape="books" />}
      {data && data.total === 0 && <p className="text-sm text-zinc-400">{t('No other books have this.')}</p>}
      {data && <BookGrid books={data.items} />}
      {data && data.items.length < data.total && (
        <button className="btn-quiet gap-2" disabled={busy} onClick={more}>
          {busy ? <><Spinner />{t('Loading more')}</> : t('More')}
        </button>
      )}
    </div>
  );
}
