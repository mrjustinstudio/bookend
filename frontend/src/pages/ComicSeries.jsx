import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { t, tp } from '../i18n.js';
import { saveSeriesDirection, SERIES_DIRECTIONS } from '../reader/settings.js';
import { ComicCover, issueDate } from './Comics.jsx';
import AddToCollection from '../components/AddToCollection.jsx';
import { Loading, Problem } from '../components/States.jsx';

export function placeLabel(place) {
  if (!place) return null;
  if (place.finished) return t('Finished'); // as on the phone
  return t('Page {page} of {pages}', { page: place.page + 1, pages: place.pages });
}

export default function ComicSeries() {
  const { id } = useParams();
  const [series, setSeries] = useState(null);
  const [error, setError] = useState(null);
  const [collecting, setCollecting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);

  // Another series starts the page afresh.
  const [shownId, setShownId] = useState(id);
  if (shownId !== id) {
    setShownId(id);
    setSeries(null);
    setCollecting(false);
  }

  useEffect(() => {
    api(`/comics/series/${id}`).then(setSeries).catch((e) => setError(e));
  }, [id]);

  if (error) return <Problem error={error} />;
  if (!series) return <Loading shape="title" />;

  const first = series.chapters[0];
  const next = series.continue_id ? series.chapters.find((c) => c.id === series.continue_id) : null;
  const target = next || first;
  const changeDirection = (direction) => {
    const before = series.direction;
    setSeries((s) => ({ ...s, direction }));
    setSaving(true);
    setSaveError(null);
    saveSeriesDirection(id, direction)
      .catch((e) => {
        setSeries((s) => ({ ...s, direction: before }));
        setSaveError(e.message);
      })
      .finally(() => setSaving(false));
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="w-40 shrink-0">
          <ComicCover src={series.cover} title={series.name} />
        </div>
        <div className="space-y-3">
          <h1 className="text-2xl font-semibold">{series.name}</h1>
          <p className="text-sm text-zinc-400">
            {tp(series.chapters.length, '{n} issue', '{n} issues')}
            {series.order ? ` · ${t('Reading order: the files in this folder, in number order')}` : ''}
            {series.magazine ? ` · ${t('Magazine, newest issue first')}` : ''}
            {series.manga ? ` · ${t('Manga')}` : ''}
          </p>
          {!series.order && (
            <label className="flex flex-wrap items-center gap-2 text-sm text-zinc-300">
              {t('Page order')}
              <select className="field w-auto" value={series.direction || 'auto'} disabled={saving}
                onChange={(e) => changeDirection(e.target.value)}>
                {SERIES_DIRECTIONS.map(([key, name]) => (
                  <option key={key} value={key}>{key === 'auto' ? (series.manga ? t('My setting (Auto: right to left for manga)') : t('My setting')) : name}</option>
                ))}
              </select>
            </label>
          )}
          {saveError && <p role="alert" className="text-sm text-red-400">{saveError}</p>}
          <div className="flex flex-wrap gap-2">
            {target && (
              <Link className="btn" to={`/comics/read/${target.id}`}>
                {next ? t('Continue: {title}', { title: next.title }) : t('Start reading')}
              </Link>
            )}
            <button className="btn-quiet" aria-expanded={collecting} onClick={() => setCollecting(!collecting)}>
              {t('Add to a collection')}
            </button>
            <Link className="btn-quiet" to={`/cover/kavita/${id}`}>{t('Choose my cover')}</Link>
          </div>
        </div>
      </div>
      {collecting && <AddToCollection itemId={String(id)} source="kavita" onClose={() => setCollecting(false)} />}
      {series.chapters.length === 0 && <p className="text-sm text-zinc-400">{t('Kavita has no pages for this one yet.')}</p>}
      <ol className="divide-y divide-zinc-800 rounded-lg border border-zinc-800">
        {series.chapters.map((c, i) => {
          // A heading where a new group starts.
          const lastGroup = i > 0 ? series.chapters[i - 1].group : undefined;
          const heading = c.group !== lastGroup && c.group ? c.group : null;
          return (
            <li key={c.id}>
              {heading && <p className="bg-zinc-900 px-4 py-1.5 text-xs font-medium uppercase text-zinc-400">{heading}</p>}
              <Link to={`/comics/read/${c.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-zinc-900"
                aria-current={c.id === series.continue_id ? 'true' : undefined}>
                <span className="text-sm">
                  {c.title}
                  {c.date && <span className="text-zinc-400"> · {issueDate(c.date)}</span>}
                </span>
                <span className={`text-xs ${c.place && c.place.finished ? 'text-emerald-400' : 'text-zinc-400'}`}>
                  {placeLabel(c.place) || tp(c.pages, '{n} page', '{n} pages')}
                </span>
              </Link>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
