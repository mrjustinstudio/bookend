import { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { t, tp } from '../i18n.js';
import { Cover } from '../components/BookCard.jsx';
import { Loading, Problem } from '../components/States.jsx';

// Files in the order a person would number them: "2.jpg" before "10.jpg".
export function inOrder(files) {
  return [...files].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }));
}

// Each book in order with the picture of the same place, as far as both go.
export function pairUp(books, files) {
  return books.map((book, n) => ({ book, file: files[n] || null }));
}

function targetOf(book) {
  return `${book.source === 'kavita' ? 'kavita' : 'abs'}:${book.id}`;
}

// A picture's preview, from the person's own device.
function Preview({ file }) {
  const url = useMemo(
    () => (file && typeof URL.createObjectURL === 'function' ? URL.createObjectURL(file) : null),
    [file],
  );
  useEffect(() => () => url && URL.revokeObjectURL(url), [url]);
  if (!url) return <div className="flex aspect-square w-full items-center justify-center rounded-md bg-zinc-800 p-1 text-center text-[10px] text-zinc-400">{file ? file.name : ''}</div>;
  // Reviewed (CodeQL xss-through-dom): url is a blob: address the browser made for the file
  // the person picked on their own device, and an <img> can't run anything from it.
  // codeql[js/xss-through-dom]
  return <img src={url} alt="" className="aspect-square w-full rounded-md bg-zinc-800 object-contain" />;
}

// Use a cover set: several pictures at once, matched to a series' or a
// collection's books in order (the files in name order). Only the person
// sees them; each also joins that book's gallery.
export default function CoverSet() {
  const { libraryId, seriesId, kind, id } = useParams();
  const series = Boolean(seriesId);
  const path = series ? `/libraries/${libraryId}/series/${seriesId}` : `/collections/${kind}/${id}`;
  const back = series ? `/series/${libraryId}/${seriesId}` : `/collections/${kind}/${id}`;
  const [data, setData] = useState(null);
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const [problems, setProblems] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    api(path)
      .then(setData)
      .catch((e) => setError(e));
  }, [path]);

  const books = useMemo(() => (data ? data.items || data.books || [] : []), [data]);
  const pairs = pairUp(books, files);
  const using = pairs.filter((p) => p.file);

  async function save() {
    setBusy(true);
    setProblems([]);
    const failed = [];
    let n = 0;
    for (const p of using) {
      n += 1;
      setDone(t('Saving {n} of {total}…', { n, total: using.length }));
      try {
        await api(`/pictures?${new URLSearchParams({ target: targetOf(p.book), choose: 'true' })}`, { method: 'POST', file: p.file });
      } catch (e) {
        failed.push(`${p.book.title}: ${e.message}`);
      }
    }
    setProblems(failed);
    // English says "covers" even for one ("1 of 1 covers changed.").
    setDone(tp(using.length, '{done} of {n} covers changed.', '{done} of {n} covers changed.', { done: using.length - failed.length }));
    setBusy(false);
    if (!failed.length) setFiles([]);
    api(path).then(setData).catch(() => {});
  }

  if (error) return <Problem error={error} />;
  if (!data) return <Loading shape="pictures" />;
  const name = data.name || data.title || '';
  return (
    <div className="max-w-4xl space-y-4">
      <p className="text-sm"><Link className="text-zinc-400 hover:text-sky-400" to={back}>{name}</Link></p>
      <h1 className="text-xl font-semibold">{t('Use a cover set')}</h1>
      <p className="text-sm text-zinc-400">
        {t('Pick a picture for each book, all at once. They’re matched in order: the pictures sorted by file name (1, 2, 3…) go with the books as listed. Only you see these covers.')}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <label className={`btn cursor-pointer ${busy ? 'pointer-events-none opacity-50' : ''}`}>
          {t('Pick pictures')}
          <input type="file" multiple className="sr-only" accept="image/jpeg,image/png,image/webp,image/gif" disabled={busy}
            onChange={(e) => {
              setFiles(inOrder(e.target.files || []));
              setDone(null);
              setProblems([]);
              e.target.value = '';
            }} />
        </label>
        {using.length > 0 && (
          <button type="button" className="btn" disabled={busy} onClick={save}>
            {tp(using.length, 'Use these {n} cover', 'Use these {n} covers')}
          </button>
        )}
        {files.length > books.length && (
          <span className="text-sm text-amber-400">
            {/* English says "pictures" even for one. */}
            {tp(files.length - books.length, '{n} more pictures than books: the last ones are left out.', '{n} more pictures than books: the last ones are left out.')}
          </span>
        )}
      </div>
      {done && <p role="status" className="text-sm text-emerald-400">{done}</p>}
      {problems.length > 0 && (
        <ul role="alert" className="list-disc pl-5 text-sm text-red-400">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
      )}
      <ol className="space-y-2" aria-label={t('Books and pictures')}>
        {pairs.map(({ book, file }, n) => (
          <li key={`${book.source || 'abs'}-${book.id}`} className="flex items-center gap-3">
            <span className="w-6 text-right text-sm text-zinc-500">{n + 1}</span>
            <div className="w-16 shrink-0"><Cover src={book.cover} title={book.title} width={200} /></div>
            <span aria-hidden="true" className="text-zinc-500">→</span>
            <div className="w-16 shrink-0">{file ? <Preview file={file} /> : <div className="aspect-square w-full rounded-md border border-dashed border-zinc-700" />}</div>
            <span className="min-w-0 flex-1 truncate text-sm">{book.title}{file ? <span className="text-zinc-500">{` · ${file.name}`}</span> : null}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
