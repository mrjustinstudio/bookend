import { useCallback, useEffect, useState } from 'react';
import { Link, Navigate, useParams } from 'react-router';
import { PillTab, PillTabs } from '../components/PillTabs.jsx';
import { api } from '../api.js';
import { N, dateLocale, t, tp } from '../i18n.js';
import SearchArea, { NothingFound, SearchButton, useSearching, useTypeToSearch } from '../components/Searching.jsx';
import { withBase } from '../base.js';
import { Loading, Problem } from '../components/States.jsx';

export const COMIC_ORDERS = [
  { value: 'name', label: N('Name') },
  { value: 'added', label: N('Recently added') },
  { value: 'issue', label: N('Newest issue') },
  { value: 'read', label: N('Recently read') },
];

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
  'November', 'December'];

// A magazine issue's date ("2024-05-01"): "May 2024", or "May 15, 2024" when
// it has a day (Kavita puts the 1st when ComicInfo has only a month). In
// another language, written its way ("mayo de 2024").
export function issueDate(text) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(text || '');
  if (!m) return null;
  const month = MONTHS[Number(m[2]) - 1];
  if (!month) return null;
  const locale = dateLocale();
  if (locale) {
    const day = m[3] === '01' ? {} : { day: 'numeric' };
    const date = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, m[3] === '01' ? 1 : Number(m[3])));
    return date.toLocaleDateString(locale, { year: 'numeric', month: 'long', ...day, timeZone: 'UTC' });
  }
  return m[3] === '01' ? `${month} ${m[1]}` : `${month} ${Number(m[3])}, ${m[1]}`;
}
const PAGE_SIZE = 60;

export function ComicCover({ src, title }) {
  if (!src) {
    return (
      <div className="flex aspect-[2/3] w-full items-center justify-center rounded-md bg-zinc-800 p-2 text-center text-xs text-zinc-400">
        {title}
      </div>
    );
  }
  return <img src={withBase(src)} alt="" loading="lazy" className="aspect-[2/3] w-full rounded-md bg-zinc-800 object-cover" />;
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

export function SeriesGrid({ items }) {
  return (
    <div className="cover-grid">
      {items.map((s) => (
        <SeriesCard key={s.id} series={s} note={s.order ? `${tp(s.issues, '{n} issue', '{n} issues')} · ${t('Reading order')}` : null} />
      ))}
    </div>
  );
}

function Shelf({ libraryId, magazines }) {
  // Magazines open with the one that has the newest issue first.
  const [order, setOrder] = useState(magazines ? 'issue' : 'name');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  // One page of series (page 1 starts the list again).
  const fetchPage = useCallback(
    (page) => api(`/comics/libraries/${libraryId}/series?sort=${order}&page=${page}&size=${PAGE_SIZE}`)
      .then((r) => {
        setData((old) => (page === 1 || !old ? r : { ...r, items: [...old.items, ...r.items] }));
        setError(null);
      }, (e) => setError(e.message))
      .finally(() => setBusy(false)),
    [libraryId, order],
  );

  // Show more waits for its page. (The first page needs no wait: the button
  // only shows once there's a list.)
  const load = (page) => {
    setBusy(true);
    return fetchPage(page);
  };

  // A new sort starts the list again.
  const [listed, setListed] = useState({ libraryId, order });
  if (listed.libraryId !== libraryId || listed.order !== order) {
    setListed({ libraryId, order });
    setData(null);
  }

  useEffect(() => {
    fetchPage(1);
  }, [fetchPage]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <select className="field w-auto" aria-label={t('Sort by')} value={order} onChange={(e) => setOrder(e.target.value)}>
          {COMIC_ORDERS.map((o) => (
            <option key={o.value} value={o.value}>{t(o.label)}</option>
          ))}
        </select>
        {data && <span className="text-sm text-zinc-400">{tp(data.total, '{n} series', '{n} series')}</span>}
      </div>
      {error && <Problem error={error} />}
      {!data && !error && <Loading shape="comics" />}
      {data && data.items.length === 0 && <p className="text-sm text-zinc-400">{magazines ? t('No magazines here.') : t('No comics here.')}</p>}
      {data && <SeriesGrid items={data.items} />}
      {data && data.page < data.pages && (
        <button className="btn-quiet" disabled={busy} onClick={() => load(data.page + 1)}>
          {t('Show more')}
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
  const { run, stop } = search;

  // Searches as you type; Find or Enter searches at once.
  const typing = useTypeToSearch((words, { least }) => {
    setFound(null);
    setError(null);
    run({ words, least }, () => api(`/comics/search?q=${encodeURIComponent(words)}`), setFound, setError);
  }, () => {
    stop();
    setFound(null);
    setError(null);
  });

  const submit = (e) => {
    e.preventDefault();
    typing.now(q);
  };

  return (
    <div className="space-y-3">
      <form role="search" className="flex gap-2" onSubmit={submit}>
        <input className="field" type="search" placeholder={t('Find a comic')} aria-label={t('Find a comic')} value={q}
          onChange={(e) => {
            setQ(e.target.value);
            typing.typed(e.target.value);
          }} />
        <SearchButton searching={search.searching} className="btn-quiet">{t('Find')}</SearchButton>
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

  if (error) return <Problem error={error} />;
  if (!libs) return <Loading shape="comics" />;
  if (libs.length === 0) return <p className="text-sm text-zinc-400">{t('Kavita has no comics libraries Bookend can see.')}</p>;
  if (!libraryId || !libs.some((l) => String(l.id) === libraryId)) {
    return <Navigate to={`/comics/${libs[0].id}`} replace />;
  }
  return (
    <div className="space-y-4">
      <h1 className="sr-only">{t('Comics')}</h1>
      <ComicSearch />
      <PillTabs label={t('Comics libraries')}>
        {libs.map((l) => (
          <PillTab key={l.id} to={`/comics/${l.id}`}>{l.name}</PillTab>
        ))}
        <PillTab to="/collections">{t('Collections')}</PillTab>
      </PillTabs>
      <Shelf key={libraryId} libraryId={libraryId} magazines={libs.find((l) => String(l.id) === libraryId).magazines} />
    </div>
  );
}
