import { useState } from 'react';
import { api } from '../api.js';
import SearchArea, { bookWords, NothingFound, SearchButton, useSearching } from './Searching.jsx';
import { withBase } from '../base.js';
import { N, t } from '../i18n.js';

export const PROVIDERS = [
  { value: 'best', label: N('Best') },
  { value: 'all', label: N('Everywhere') },
  { value: 'openlibrary', label: 'Open Library' },
  { value: 'audible', label: 'Audible' },
  { value: 'itunes', label: 'Apple Books' },
  { value: 'google', label: 'Google Books' },
];
const MAX_PICTURE = 10 * 1024 * 1024;

// Cover pictures from Audiobookshelf's cover search, shown through Bookend.
// `onPick(result)` gets the picture chosen. Used by admins (Fix this book) and,
// later, by anyone choosing their own cover.
export function CoverSearch({ itemId, title, author, onPick, busy }) {
  const [q, setQ] = useState({ title: title || '', author: author || '', provider: 'best' });
  const [found, setFound] = useState(null);
  const [error, setError] = useState(null);
  const search = useSearching();

  const submit = (e) => {
    e.preventDefault();
    const params = new URLSearchParams({ provider: q.provider, title: q.title, author: q.author }).toString();
    setFound(null);
    setError(null);
    search.run({ words: bookWords(q.title.trim(), q.author.trim()), key: params },
      () => api(`/items/${itemId}/covers?${params}`), (r) => setFound(r.results || []), setError);
  };

  return (
    <div className="space-y-3">
      <form className="flex flex-wrap items-end gap-2" onSubmit={submit} noValidate aria-label={t('Search for covers')}>
        <label className="space-y-1 text-sm">
          <span className="block text-zinc-400">{t('Title')}</span>
          <input className="field" value={q.title} onChange={(e) => setQ({ ...q, title: e.target.value })} />
        </label>
        <label className="space-y-1 text-sm">
          <span className="block text-zinc-400">{t('Author')}</span>
          <input className="field" value={q.author} onChange={(e) => setQ({ ...q, author: e.target.value })} />
        </label>
        <label className="space-y-1 text-sm">
          <span className="block text-zinc-400">{t('Look on')}</span>
          <select className="field w-auto" value={q.provider} onChange={(e) => setQ({ ...q, provider: e.target.value })}>
            {PROVIDERS.map((p) => <option key={p.value} value={p.value}>{t(p.label)}</option>)}
          </select>
        </label>
        <SearchButton searching={search.searching} disabled={!q.title.trim()} />
      </form>
      <SearchArea search={search} shape="pictures" />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {found && found.length === 0 && <NothingFound words={search.words}>{t('Try other words or another place.')}</NothingFound>}
      {found && found.length > 0 && (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(7rem,1fr))] gap-3" aria-label={t('Covers found')}>
          {found.map((f, i) => (
            <li key={f.token}>
              <button type="button" className="group block w-full space-y-1 text-left" disabled={busy}
                onClick={() => onPick(f)} aria-label={t('Use cover {n} from {from}', { n: i + 1, from: f.from })}>
                <img src={withBase(f.picture)} alt="" loading="lazy"
                  className="aspect-square w-full rounded-md bg-zinc-800 object-contain group-hover:ring-2 group-hover:ring-sky-500" />
                <span className="block truncate text-xs text-zinc-500">{f.from}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const list = (text) => text.split(',').map((x) => x.trim()).filter(Boolean);

function detailsFrom(book) {
  return {
    title: book.title || '',
    subtitle: book.subtitle || '',
    authors: (book.authors || []).map((a) => a.name).join(', '),
    narrators: (book.narrators || []).join(', '),
    series: (book.series_list || []).map((s) => (s.sequence ? `${s.name} #${s.sequence}` : s.name)).join(', '),
    description: book.description || '',
    publisher: book.publisher || '',
    published_year: book.published_year || '',
    isbn: book.isbn || '',
    language: book.language || '',
    genres: (book.genres || []).join(', '),
    tags: (book.tags || []).join(', '),
  };
}

// "Series #2, Other #1.5" as Audiobookshelf's series list.
export function seriesList(text) {
  return list(text).map((part) => {
    const m = part.match(/^(.*?)\s*#\s*([\d.]+)$/);
    return m ? { name: m[1], sequence: m[2] } : { name: part, sequence: null };
  });
}

const FIELDS = [
  ['title', N('Title')],
  ['subtitle', N('Subtitle')],
  ['authors', N('Authors (commas between people)')],
  ['narrators', N('Narrators (commas between people)')],
  ['series', N('Series and number ("Rama #2")')],
  ['publisher', N('Publisher')],
  ['published_year', N('Year published')],
  ['isbn', N('ISBN')],
  ['language', N('Language')],
  ['genres', N('Genres (commas between)')],
  ['tags', N('Tags (commas between)')],
];

// Admins: fix a book's cover and details in Audiobookshelf, so every app sees it.
export default function FixBook({ book, onSaved, onClose }) {
  const [tab, setTab] = useState('cover');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  const [error, setError] = useState(null);
  const [link, setLink] = useState('');
  const [form, setForm] = useState(() => detailsFrom(book));

  const run = async (work, done) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await work();
      setNote(done);
      onSaved();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const useFound = (f) =>
    run(() => api(`/items/${book.id}/cover`, { method: 'POST', body: { found: f.token } }), t('Cover saved.'));
  const useLink = (e) => {
    e.preventDefault();
    run(() => api(`/items/${book.id}/cover`, { method: 'POST', body: { link: link.trim() } }), t('Cover saved.'));
  };
  const upload = (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file) return;
    if (file.size > MAX_PICTURE) {
      setError(t('That picture is bigger than 10 MB.'));
      return;
    }
    run(() => api(`/items/${book.id}/cover/upload`, { method: 'POST', file }), t('Cover saved.'));
  };
  const saveDetails = (e) => {
    e.preventDefault();
    const body = {
      title: form.title.trim(),
      subtitle: form.subtitle,
      authors: list(form.authors),
      narrators: list(form.narrators),
      series: seriesList(form.series),
      description: form.description,
      publisher: form.publisher,
      published_year: form.published_year.trim(),
      isbn: form.isbn.trim(),
      language: form.language,
      genres: list(form.genres),
      tags: list(form.tags),
    };
    if (!body.title) {
      setError(t('A book needs a title.'));
      return;
    }
    run(() => api(`/items/${book.id}/details`, { method: 'PATCH', body }), t('Details saved.'));
  };

  const tabClass = (on) => `tab ${on ? 'bg-zinc-800 text-sky-400' : 'text-zinc-300 hover:text-zinc-50'}`;
  return (
    <section className="card max-w-3xl space-y-4" aria-label={t('Fix this book')}>
      <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label={t('What to fix')}>
        <button type="button" role="tab" aria-selected={tab === 'cover'} className={tabClass(tab === 'cover')}
          onClick={() => setTab('cover')}>{t('Cover')}</button>
        <button type="button" role="tab" aria-selected={tab === 'details'} className={tabClass(tab === 'details')}
          onClick={() => setTab('details')}>{t('Details')}</button>
        <button type="button" className="btn-quiet ml-auto" onClick={onClose}>{t('Close')}</button>
      </div>
      {tab === 'cover' && (
        <div className="space-y-4">
          <CoverSearch itemId={book.id} title={book.title} author={book.author} onPick={useFound} busy={busy} />
          <div className="flex flex-wrap items-end gap-4 border-t border-zinc-800 pt-3">
            <label className="btn-quiet cursor-pointer">
              {t('Upload a picture')}
              <input type="file" accept="image/jpeg,image/png,image/webp,image/gif" className="sr-only" onChange={upload} disabled={busy} />
            </label>
            <form className="flex flex-1 flex-wrap items-end gap-2" onSubmit={useLink} noValidate>
              <label className="flex-1 space-y-1 text-sm">
                <span className="block text-zinc-400">{t("Or a picture's web address")}</span>
                <input className="field" type="url" placeholder="https://" value={link} onChange={(e) => setLink(e.target.value)} />
              </label>
              <button className="btn-quiet" disabled={busy || !/^https?:\/\//.test(link.trim())}>{t('Use this link')}</button>
            </form>
          </div>
        </div>
      )}
      {tab === 'details' && (
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={saveDetails} noValidate aria-label={t('Book details')}>
          {FIELDS.map(([key, label]) => (
            <label key={key} className="space-y-1 text-sm">
              <span className="block text-zinc-400">{t(label)}</span>
              <input className="field" value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
            </label>
          ))}
          <label className="space-y-1 text-sm sm:col-span-2">
            <span className="block text-zinc-400">{t('Description')}</span>
            <textarea className="field min-h-32" value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </label>
          <div className="sm:col-span-2">
            <button className="btn" disabled={busy}>{busy ? t('Saving…') : t('Save details')}</button>
          </div>
        </form>
      )}
      {busy && <p role="status" className="text-sm text-zinc-400">{t('Saving in Audiobookshelf…')}</p>}
      {note && <p role="status" className="text-sm text-emerald-400">{note}</p>}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
    </section>
  );
}
