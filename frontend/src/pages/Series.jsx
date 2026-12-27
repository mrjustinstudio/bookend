import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { BookGrid } from '../components/BookCard.jsx';
import { plainText } from '../format.js';

export default function Series() {
  const { libraryId, seriesId } = useParams();
  const [series, setSeries] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setSeries(null);
    api(`/libraries/${libraryId}/series/${seriesId}`)
      .then(setSeries)
      .catch((e) => setError(e.message));
  }, [libraryId, seriesId]);

  if (error) return <p role="alert" className="text-sm text-red-400">{error}</p>;
  if (!series) return <p className="text-sm text-zinc-400">Loading…</p>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 className="text-2xl font-semibold">{series.name}</h2>
        {series.items.length > 1 && (
          <Link className="btn-quiet" to={`/cover-set/series/${libraryId}/${seriesId}`}>Use a cover set</Link>
        )}
      </div>
      {series.description && <p className="max-w-3xl text-sm text-zinc-300">{plainText(series.description)}</p>}
      <BookGrid books={series.items} />
    </div>
  );
}
