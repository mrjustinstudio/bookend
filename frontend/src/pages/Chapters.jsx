import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import ChapterFinder from '../components/ChapterFinder.jsx';
import { formatDuration } from '../format.js';

function details(book) {
  return [
    book.author,
    formatDuration(book.duration),
    `${book.files} file${book.files === 1 ? '' : 's'}`,
    book.chapters === 0 ? 'no chapters' : 'one chapter',
    book.asin ? `ASIN ${book.asin}` : 'no ASIN',
    book.library,
  ].filter(Boolean).join(' · ');
}

// Admins: audiobooks with one chapter or none, and a way to find Audible's
// chapters for each. Looking changes nothing; only Save chapters does.
export default function Chapters() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState(null);
  const [saved, setSaved] = useState({});
  const [withAsin, setWithAsin] = useState(false);

  useEffect(() => {
    api('/admin/chapters/missing').then(setData).catch((e) => setError(e.message));
  }, []);

  const books = data ? data.books.filter((b) => !withAsin || b.asin) : [];

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <div>
        <h2 className="text-xl font-semibold">Chapters</h2>
        <p className="max-w-3xl text-sm text-zinc-400">
          Audiobooks with one chapter or none, so there’s nothing to skip between. Find chapters finds the
          book on Audible (by its ASIN, or by title and author when it has none) and shows Audible’s list
          next to your file before anything is saved.
        </p>
      </div>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {!data && !error && <p className="text-sm text-zinc-400">Looking through the library…</p>}
      {data && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-zinc-300">
            {data.books.length
              ? `${data.books.length} of ${data.checked} audiobooks have one chapter or none.`
              : `All ${data.checked} audiobooks have chapters.`}
          </p>
          {data.books.length > 0 && (
            <label htmlFor="with-asin" className="check">
              <input id="with-asin" type="checkbox" className="h-5 w-5 accent-sky-500" checked={withAsin}
                onChange={(e) => setWithAsin(e.target.checked)} />
              <span className="text-sm">Only books with an ASIN</span>
            </label>
          )}
        </div>
      )}
      <ul className="space-y-2">
        {books.map((b) => (
          <li key={b.id} className="space-y-3 rounded-lg border border-zinc-800 p-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="min-w-0 flex-1">
                <Link to={`/book/${b.id}`} className="font-medium hover:text-sky-400">{b.title}</Link>
                <p className="text-sm text-zinc-400">{details(b)}</p>
                {saved[b.id] && <p className="text-sm text-emerald-400">Saved {saved[b.id]} chapters.</p>}
              </div>
              <button type="button" className="btn-quiet" aria-expanded={open === b.id}
                onClick={() => setOpen(open === b.id ? null : b.id)}>
                {open === b.id ? 'Close' : 'Find chapters'}
              </button>
            </div>
            {open === b.id && (
              <ChapterFinder itemId={b.id}
                onSaved={(r, asin) => {
                  setSaved((s) => ({ ...s, [b.id]: r.saved }));
                  if (r.asin_saved) {
                    setData((d) => ({ ...d, books: d.books.map((x) => (x.id === b.id ? { ...x, asin } : x)) }));
                  }
                }} />
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
