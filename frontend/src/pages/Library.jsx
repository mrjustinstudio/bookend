import { useCallback, useEffect, useState } from 'react';
import { NavLink, Navigate, useParams } from 'react-router';
import { api } from '../api.js';
import { BookGrid } from '../components/BookCard.jsx';

const PAGE = 48;
// The tab with every library at once, one card per book.
export const ALL = 'all';
// Each choice is a sort plus a direction.
export const ORDERS = [
  { value: 'title', label: 'Title', sort: 'title', desc: false },
  { value: 'author', label: 'Author', sort: 'author', desc: false },
  { value: 'added', label: 'Recently added', sort: 'added', desc: true },
  { value: 'published', label: 'Year published', sort: 'published', desc: true },
  { value: 'length', label: 'Longest', sort: 'length', desc: true },
];
export const SHOWS = [
  { value: 'all', label: 'All' },
  { value: 'not-started', label: 'Not started' },
  { value: 'in-progress', label: 'In progress' },
  { value: 'finished', label: 'Finished' },
];

export function itemsPath(libraryId, { page, order, show }) {
  const o = ORDERS.find((x) => x.value === order) || ORDERS[0];
  const params = new URLSearchParams({ page: String(page), limit: String(PAGE), sort: o.sort, desc: String(o.desc), show });
  return libraryId === ALL ? `/all?${params}` : `/libraries/${libraryId}/items?${params}`;
}

const tabClass = ({ isActive }) =>
  `tab ${isActive ? 'bg-zinc-800 text-sky-400' : 'text-zinc-300 hover:text-white'}`;

function Items({ libraryId }) {
  const [order, setOrder] = useState('title');
  const [show, setShow] = useState('all');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    async (page) => {
      setBusy(true);
      try {
        const r = await api(itemsPath(libraryId, { page, order, show }));
        setData((old) => (page === 0 || !old ? r : { ...r, items: [...old.items, ...r.items] }));
        setError(null);
      } catch (e) {
        setError(e.message);
      } finally {
        setBusy(false);
      }
    },
    [libraryId, order, show],
  );

  useEffect(() => {
    setData(null);
    load(0);
  }, [load]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <select className="field w-auto" aria-label="Sort by" value={order} onChange={(e) => setOrder(e.target.value)}>
          {ORDERS.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
        <select className="field w-auto" aria-label="Show" value={show} onChange={(e) => setShow(e.target.value)}>
          {SHOWS.map((s) => (
            <option key={s.value} value={s.value}>{s.label}</option>
          ))}
        </select>
        {data && <span className="text-sm text-zinc-400">{data.total} book{data.total === 1 ? '' : 's'}</span>}
      </div>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {!data && !error && <p className="text-sm text-zinc-400">Loading…</p>}
      {data && data.items.length === 0 && <p className="text-sm text-zinc-400">No books here.</p>}
      {data && <BookGrid books={data.items} />}
      {data && data.items.length < data.total && (
        <button className="btn-quiet" disabled={busy} onClick={() => load(data.page + 1)}>
          Show more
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
      .catch((e) => setError(e.message));
  }, []);

  if (error) return <p role="alert" className="text-sm text-red-400">{error}</p>;
  if (!libs) return <p className="text-sm text-zinc-400">Loading…</p>;
  if (libs.length === 0) return <p className="text-sm text-zinc-400">You don't have any libraries yet.</p>;
  if (!libraryId || (libraryId !== ALL && !libs.some((l) => l.id === libraryId))) {
    return <Navigate to={`/library/${ALL}`} replace />;
  }
  return (
    <div className="space-y-4">
      <nav className="flex flex-wrap gap-1" aria-label="Libraries">
        <NavLink to={`/library/${ALL}`} className={tabClass}>All</NavLink>
        {libs.map((l) => (
          <NavLink key={l.id} to={`/library/${l.id}`} className={tabClass}>{l.name}</NavLink>
        ))}
        <NavLink to="/collections" className={tabClass}>Collections</NavLink>
      </nav>
      {libraryId === ALL && (
        <p className="text-sm text-zinc-400">One card for each book. The small icons show which kinds the library has.</p>
      )}
      <Items key={libraryId} libraryId={libraryId} />
    </div>
  );
}
