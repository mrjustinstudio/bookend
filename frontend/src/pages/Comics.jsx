import { useCallback, useEffect, useState } from 'react';
import { Link, Navigate, NavLink, useParams } from 'react-router';
import { api } from '../api.js';
import SearchArea, { NothingFound, SearchButton, useSearching } from '../components/Searching.jsx';

export const COMIC_ORDERS = [
  { value: 'name', label: 'Name' },
  { value: 'added', label: 'Recently added' },
  { value: 'read', label: 'Recently read' },
];
const PAGE_SIZE = 60;

const tabClass = ({ isActive }) =>
  `tab ${isActive ? 'bg-zinc-800 text-zinc-100' : 'text-zinc-400 hover:text-zinc-100'}`;

export function ComicCover({ src, title }) {
  if (!src) {
    return (
      <div className="flex aspect-[2/3] w-full items-center justify-center rounded-md bg-zinc-800 p-2 text-center text-xs text-zinc-400">
        {title}
      </div>
    );
  }
  return <img src={src} alt="" loading="lazy" className="aspect-[2/3] w-full rounded-md bg-zinc-800 object-cover" />;
}

export function SeriesCard({ series, note }) {
  return (
    <Link to={`/comics/series/${series.id}`} className="group block space-y-1" aria-label={series.name}>
      <ComicCover src={series.cover} title={series.name} />
      <p className="line-clamp-2 text-sm font-medium group-hover:text-sky-400">{series.name}</p>
      {note && <p className="line-clamp-1 text-xs text-zinc-400">{note}</p>}
    </Link>
  );
}

function SeriesGrid({ items }) {
  return (
    <div className="cover-grid">
      {items.map((s) => (
        <SeriesCard key={s.id} series={s} note={s.order ? `${s.issues} issues · Reading order` : null} />
      ))}
    </div>
  );
}

function Shelf({ libraryId }) {
  const [order, setOrder] = useState('name');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    async (page) => {
      setBusy(true);
      try {
        const r = await api(`/comics/libraries/${libraryId}/series?sort=${order}&page=${page}&size=${PAGE_SIZE}`);
        setData((old) => (page === 1 || !old ? r : { ...r, items: [...old.items, ...r.items] }));
        setError(null);
      } catch (e) {
        setError(e.message);
      } finally {
        setBusy(false);
      }
    },
    [libraryId, order],
  );

  useEffect(() => {
    setData(null);
    load(1);
  }, [load]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <select className="field w-auto" aria-label="Sort by" value={order} onChange={(e) => setOrder(e.target.value)}>
          {COMIC_ORDERS.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
        {data && <span className="text-sm text-zinc-400">{data.total} series</span>}
      </div>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {!data && !error && <p className="text-sm text-zinc-400">Loading…</p>}
      {data && data.items.length === 0 && <p className="text-sm text-zinc-400">No comics here.</p>}
      {data && <SeriesGrid items={data.items} />}
      {data && data.page < data.pages && (
        <button className="btn-quiet" disabled={busy} onClick={() => load(data.page + 1)}>
          Show more
        </button>
      )}
    </div>
  );
}

function ComicSearch() {
  const [q, setQ] = useState('');
  const [found, setFound] = useState(null);
  const [error, setError] = useState(null);
  const search = useSearching();

  const submit = (e) => {
    e.preventDefault();
    const words = q.trim();
    setFound(null);
    setError(null);
    if (words) search.run({ words }, () => api(`/comics/search?q=${encodeURIComponent(words)}`), setFound, setError);
    else search.stop();
  };

  return (
    <div className="space-y-3">
      <form role="search" className="flex gap-2" onSubmit={submit}>
        <input className="field" type="search" placeholder="Find a comic" aria-label="Find a comic" value={q}
          onChange={(e) => setQ(e.target.value)} />
        <SearchButton searching={search.searching} className="btn-quiet">Find</SearchButton>
      </form>
      <SearchArea search={search} shape="comics" />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {found && found.length === 0 && <NothingFound words={search.words} />}
      {found && found.length > 0 && <SeriesGrid items={found} />}
    </div>
  );
}

export default function Comics() {
  const { libraryId } = useParams();
  const [libs, setLibs] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/comics/libraries').then(setLibs).catch((e) => setError(e.message));
  }, []);

  if (error) return <p role="alert" className="text-sm text-red-400">{error}</p>;
  if (!libs) return <p className="text-sm text-zinc-400">Loading…</p>;
  if (libs.length === 0) return <p className="text-sm text-zinc-400">Kavita has no comics libraries Bookend can see.</p>;
  if (!libraryId || !libs.some((l) => String(l.id) === libraryId)) {
    return <Navigate to={`/comics/${libs[0].id}`} replace />;
  }
  return (
    <div className="space-y-4">
      <ComicSearch />
      <nav className="flex flex-wrap gap-1" aria-label="Comics libraries">
        {libs.map((l) => (
          <NavLink key={l.id} to={`/comics/${l.id}`} className={tabClass}>{l.name}</NavLink>
        ))}
        <NavLink to="/collections" className={tabClass}>Collections</NavLink>
      </nav>
      <Shelf key={libraryId} libraryId={libraryId} />
    </div>
  );
}
