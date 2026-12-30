import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { t } from '../i18n.js';
import { BookGrid } from '../components/BookCard.jsx';
import { plainText } from '../format.js';
import { Loading, Problem } from '../components/States.jsx';

export default function Series() {
  const { libraryId, seriesId } = useParams();
  const [series, setSeries] = useState(null);
  const [error, setError] = useState(null);

  // Another series starts the page afresh.
  const [shown, setShown] = useState({ libraryId, seriesId });
  if (shown.libraryId !== libraryId || shown.seriesId !== seriesId) {
    setShown({ libraryId, seriesId });
    setSeries(null);
  }

  useEffect(() => {
    api(`/libraries/${libraryId}/series/${seriesId}`)
      .then(setSeries)
      .catch((e) => setError(e));
  }, [libraryId, seriesId]);

  if (error) return <Problem error={error} />;
  if (!series) return <Loading shape="books" />;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h1 className="text-2xl font-semibold">{series.name}</h1>
        {series.items.length > 1 && (
          <Link className="btn-quiet" to={`/cover-set/series/${libraryId}/${seriesId}`}>{t('Use a cover set')}</Link>
        )}
      </div>
      {series.description && <p className="max-w-3xl text-sm text-zinc-300">{plainText(series.description)}</p>}
      <BookGrid books={series.items} />
    </div>
  );
}
