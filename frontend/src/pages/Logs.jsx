import { useCallback, useEffect, useState } from 'react';
import { api } from '../api.js';
import { LEAST_MS, NothingFound, Placeholders, SearchButton, SearchingNote, useSearching } from '../components/Searching.jsx';
import { t } from '../i18n.js';

const LEVELS = ['', 'INFO', 'WARNING', 'ERROR'];
const COLORS = { ERROR: 'text-red-400', CRITICAL: 'text-red-400', WARNING: 'text-amber-400', INFO: 'text-zinc-300', DEBUG: 'text-zinc-500' };

export default function Logs() {
  const [level, setLevel] = useState('');
  const [q, setQ] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const search = useSearching();
  const { run } = search;
  const words = q.trim();

  // It looks again with every letter, so the lines already here stay until the
  // newest answer comes (placeholders would only flash). Refresh clears them.
  const lookUp = useCallback(() => {
    const params = new URLSearchParams();
    if (level) params.set('level', level);
    if (words) params.set('q', words);
    const path = `/system/logs${params.toString() ? `?${params}` : ''}`;
    run({ words, key: path, least: words ? LEAST_MS : 0 }, () => api(path), (r) => setData({ ...r, words }), setError);
  }, [level, words, run]);

  // New words or a new level: the last problem goes as they're looked for.
  const [asked, setAsked] = useState({ level, words });
  if (asked.level !== level || asked.words !== words) {
    setAsked({ level, words });
    setError(null);
  }

  useEffect(() => {
    lookUp();
  }, [lookUp]);

  const refresh = () => {
    setData(null);
    setError(null);
    lookUp();
  };

  return (
    <div className="card mx-auto w-full max-w-6xl">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-lg font-medium">{t('Logs')}</h1>
        <select className="field w-auto" aria-label={t('Level')} value={level} onChange={(e) => setLevel(e.target.value)}>
          {LEVELS.map((l) => (
            <option key={l} value={l}>{l ? t('{level} and up', { level: l }) : t('Everything')}</option>
          ))}
        </select>
        <input className="field min-w-0 flex-1 sm:w-48 sm:flex-none" placeholder={t('Look for…')} aria-label={t('Look for')} value={q}
          onChange={(e) => setQ(e.target.value)} />
        <SearchButton type="button" searching={search.searching} className="btn-quiet min-w-32" onClick={refresh}>{t('Refresh')}</SearchButton>
      </div>
      {/* Keeps its height, so the lines below don't jump with every letter. */}
      <div className="min-h-6">
        <SearchingNote search={search} />
        {/* Only for the words in the box now: an old one is gone as soon as they change. */}
        {data && !search.searching && data.words === words && data.entries.length === 0 && (
          words ? <NothingFound words={words} /> : <p className="text-sm text-zinc-400">{t('Nothing logged yet.')}</p>
        )}
      </div>
      {search.searching && !data && <Placeholders shape="lines" />}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      <ul className="space-y-1 font-mono text-xs">
        {data &&
          data.entries.map((e) => (
            <li key={e.id} className="break-words">
              <span className="text-zinc-500">{e.time.replace('T', ' ').slice(0, 19)}</span>{' '}
              <span className={COLORS[e.level] || ''}>{e.level}</span>{' '}
              <span className="text-zinc-500">{e.logger}</span> {e.message}
              {e.exception && <pre className="mt-1 max-w-full overflow-x-auto whitespace-pre-wrap text-red-300">{e.exception}</pre>}
            </li>
          ))}
      </ul>
    </div>
  );
}
