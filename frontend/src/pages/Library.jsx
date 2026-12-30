import { useCallback, useEffect, useState } from 'react';
import { Navigate, useParams } from 'react-router';
import { PillTab, PillTabs } from '../components/PillTabs.jsx';
import { api } from '../api.js';
import { N, t, tp } from '../i18n.js';
import { BookGrid } from '../components/BookCard.jsx';
import { Loading, Problem } from '../components/States.jsx';

const PAGE = 48;
// The tab with every library at once, one card per book.
export const ALL = 'all';
// Each choice is a sort plus a direction.
export const ORDERS = [
  { value: 'title', label: N('Title'), sort: 'title', desc: false },
  { value: 'author', label: N('Author'), sort: 'author', desc: false },
  { value: 'added', label: N('Recently added'), sort: 'added', desc: true },
  { value: 'published', label: N('Year published'), sort: 'published', desc: true },
  { value: 'length', label: N('Longest'), sort: 'length', desc: true },
];
export const SHOWS = [
  { value: 'all', label: N('All') },
  { value: 'not-started', label: N('Not started') },
  { value: 'in-progress', label: N('In progress') },
  { value: 'finished', label: N('Finished') },
];

export function itemsPath(libraryId, { page, order, show }) {
  const o = ORDERS.find((x) => x.value === order) || ORDERS[0];
  const params = new URLSearchParams({ page: String(page), limit: String(PAGE), sort: o.sort, desc: String(o.desc), show });
  return libraryId === ALL ? `/all?${params}` : `/libraries/${libraryId}/items?${params}`;
}

function Items({ libraryId }) {
  const [order, setOrder] = useState('title');
  const [show, setShow] = useState('all');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  // One page of books (page 0 starts the list again).
  const fetchPage = useCallback(
    (page) => api(itemsPath(libraryId, { page, order, show }))
      .then((r) => {
        setData((old) => (page === 0 || !old ? r : { ...r, items: [...old.items, ...r.items] }));
        setError(null);
      }, (e) => setError(e))
      .finally(() => setBusy(false)),
    [libraryId, order, show],
  );

  // Show more waits for its page. (The first page needs no wait: the button
  // only shows once there's a list.)
  const load = (page) => {
    setBusy(true);
    return fetchPage(page);
  };

  // A new sort or choice starts the list again.
  const [listed, setListed] = useState({ libraryId, order, show });
  if (listed.libraryId !== libraryId || listed.order !== order || listed.show !== show) {
    setListed({ libraryId, order, show });
    setData(null);
  }

  useEffect(() => {
    fetchPage(0);
  }, [fetchPage]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <select className="field w-auto" aria-label={t('Sort by')} value={order} onChange={(e) => setOrder(e.target.value)}>
          {ORDERS.map((o) => (
            <option key={o.value} value={o.value}>{t(o.label)}</option>
          ))}
        </select>
        <select className="field w-auto" aria-label={t('Show')} value={show} onChange={(e) => setShow(e.target.value)}>
          {SHOWS.map((s) => (
            <option key={s.value} value={s.value}>{t(s.label)}</option>
          ))}
        </select>
        {data && <span className="text-sm text-zinc-400">{tp(data.total, '{n} book', '{n} books')}</span>}
      </div>
      {error && <Problem error={error} />}
      {!data && !error && <Loading shape="books" />}
      {data && data.items.length === 0 && <p className="text-sm text-zinc-400">{t('No books here.')}</p>}
      {data && <BookGrid books={data.items} />}
      {data && data.items.length < data.total && (
        <button className="btn-quiet" disabled={busy} onClick={() => load(data.page + 1)}>
          {t('Show more')}
        </button>
      )}
    </div>
  );
}

export default function Library() {
  const { libraryId } = useParams();
  const [libs, setLibs] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/libraries')
      .then(setLibs)
      .catch((e) => setError(e));
  }, []);

  if (error) return <Problem error={error} />;
  if (!libs) return <Loading shape="books" />;
  if (libs.length === 0) return <p className="text-sm text-zinc-400">{t("You don't have any libraries yet.")}</p>;
  if (!libraryId || (libraryId !== ALL && !libs.some((l) => l.id === libraryId))) {
    return <Navigate to={`/library/${ALL}`} replace />;
  }
  return (
    <div className="space-y-4">
      <h1 className="sr-only">{t('Library')}</h1>
      <PillTabs label={t('Libraries')}>
        <PillTab to={`/library/${ALL}`}>{t('All')}</PillTab>
        {libs.map((l) => (
          <PillTab key={l.id} to={`/library/${l.id}`}>{l.name}</PillTab>
        ))}
        <PillTab to="/collections">{t('Collections')}</PillTab>
      </PillTabs>
      {libraryId === ALL && (
        <p className="text-sm text-zinc-400">{t('One card for each book. The small icons show which kinds the library has.')}</p>
      )}
      <Items key={libraryId} libraryId={libraryId} />
    </div>
  );
}
