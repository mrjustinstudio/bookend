import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { ComicCover } from './Comics.jsx';
import AddToCollection from '../components/AddToCollection.jsx';

export function placeLabel(place) {
  if (!place) return null;
  if (place.finished) return 'Read';
  return `Page ${place.page + 1} of ${place.pages}`;
}

export default function ComicSeries() {
  const { id } = useParams();
  const [series, setSeries] = useState(null);
  const [error, setError] = useState(null);
  const [collecting, setCollecting] = useState(false);

  useEffect(() => {
    setSeries(null);
    setCollecting(false);
    api(`/comics/series/${id}`).then(setSeries).catch((e) => setError(e.message));
  }, [id]);

  if (error) return <p role="alert" className="text-sm text-red-400">{error}</p>;
  if (!series) return <p className="text-sm text-zinc-400">Loading…</p>;

  const first = series.chapters[0];
  const next = series.continue_id ? series.chapters.find((c) => c.id === series.continue_id) : null;
  const target = next || first;
  let lastGroup;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="w-40 shrink-0">
          <ComicCover src={series.cover} title={series.name} />
        </div>
        <div className="space-y-3">
          <h2 className="text-2xl font-semibold">{series.name}</h2>
          <p className="text-sm text-zinc-400">
            {series.chapters.length} {series.chapters.length === 1 ? 'issue' : 'issues'}
            {series.order ? ' · Reading order: the files in this folder, in number order' : ''}
            {series.manga ? ' · Manga, read right to left' : ''}
          </p>
          <div className="flex flex-wrap gap-2">
            {target && (
              <Link className="btn" to={`/comics/read/${target.id}`}>
                {next ? `Continue: ${next.title}` : 'Start reading'}
              </Link>
            )}
            <button className="btn-quiet" aria-expanded={collecting} onClick={() => setCollecting(!collecting)}>
              Add to a collection
            </button>
            <Link className="btn-quiet" to={`/cover/kavita/${id}`}>Choose my cover</Link>
          </div>
        </div>
      </div>
      {collecting && <AddToCollection itemId={String(id)} source="kavita" onClose={() => setCollecting(false)} />}
      {series.chapters.length === 0 && <p className="text-sm text-zinc-400">Kavita has no pages for this one yet.</p>}
      <ol className="divide-y divide-zinc-800 rounded-lg border border-zinc-800">
        {series.chapters.map((c) => {
          const heading = c.group !== lastGroup && c.group ? c.group : null;
          lastGroup = c.group;
          return (
            <li key={c.id}>
              {heading && <p className="bg-zinc-900 px-4 py-1.5 text-xs font-medium uppercase text-zinc-400">{heading}</p>}
              <Link to={`/comics/read/${c.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-zinc-900"
                aria-current={c.id === series.continue_id ? 'true' : undefined}>
                <span className="text-sm">{c.title}</span>
                <span className={`text-xs ${c.place && c.place.finished ? 'text-emerald-400' : 'text-zinc-400'}`}>
                  {placeLabel(c.place) || `${c.pages} pages`}
                </span>
              </Link>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
