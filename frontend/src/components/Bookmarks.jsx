import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { formatClock } from '../format.js';
import { BookmarkIcon } from './icons.jsx';
import ConfirmDialog, { dialogOpen } from './Confirm.jsx';
import { t } from '../i18n.js';

// Bookmarks with notes. Audiobook ones are Audiobookshelf's own (they show in
// its apps too); ebook ones are kept by Bookend. Both lists come back whole
// after every change.

export function useBookmarks(kind, itemId) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const base = `/items/${itemId}/bookmarks/${kind}`;

  useEffect(() => {
    if (!itemId) return undefined;
    let live = true;
    api(base)
      .then((d) => live && setItems(d.bookmarks))
      .catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [base, itemId]);

  const run = useCallback(async (work) => {
    setBusy(true);
    setError(null);
    try {
      setItems((await work()).bookmarks);
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setBusy(false);
    }
  }, []);

  return { items, error, busy, run, base };
}

// One bookmark: where it is (a button that goes there), its note, and Edit / Remove.
function Row({ place, placeLabel, note, onJump, onSave, onRemove, busy, needsNote }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(note);
  const [asking, setAsking] = useState(false);
  const field = useRef(null);
  useEffect(() => {
    if (editing && field.current) field.current.focus();
  }, [editing]);

  const save = async (e) => {
    e.preventDefault();
    if (await onSave(text.trim())) setEditing(false);
  };

  return (
    <li className="border-t border-zinc-800 py-2 first:border-t-0">
      {!editing ? (
        <div className="flex items-start gap-2">
          <button type="button" onClick={onJump} aria-label={t('Go to {place}', { place: placeLabel })}
            className="min-h-11 shrink-0 rounded-sm px-2 text-left text-sm text-sky-400 hover:bg-zinc-800">
            {place}
          </button>
          <p className="min-w-0 flex-1 whitespace-pre-wrap break-words py-2.5 text-sm">{note || <span className="text-zinc-500">{t('No note')}</span>}</p>
          {!asking && (
            <div className="flex shrink-0 gap-1">
              <button type="button" className="btn-quiet px-2" disabled={busy} onClick={() => { setText(note); setEditing(true); }}
                aria-label={t('Edit the note at {place}', { place: placeLabel })}>
                {t('Edit')}
              </button>
              <button type="button" className="btn-quiet px-2 text-red-400" disabled={busy} onClick={() => setAsking(true)}
                aria-label={t('Remove the bookmark at {place}', { place: placeLabel })}>
                {t('Remove')}
              </button>
            </div>
          )}
        </div>
      ) : (
        <form className="space-y-2" onSubmit={save}>
          <label className="block text-sm text-zinc-300" htmlFor={`note-${placeLabel}`}>{t('Note at {place}', { place })}</label>
          <textarea id={`note-${placeLabel}`} ref={field} className="field min-h-20 w-full" maxLength={2000} value={text}
            onChange={(e) => setText(e.target.value)} />
          <div className="flex gap-2">
            <button type="submit" className="btn" disabled={busy || (needsNote && !text.trim())}>{t('Save')}</button>
            <button type="button" className="btn-quiet" onClick={() => setEditing(false)}>{t('Cancel')}</button>
          </div>
        </form>
      )}
      {asking && (
        <ConfirmDialog title={t('Remove the bookmark at {place}?', { place: placeLabel })} action={t('Remove')} busy={busy}
          onConfirm={async () => { await onRemove(); setAsking(false); }} onCancel={() => setAsking(false)}>
          {t('It goes from Audiobookshelf’s own apps too.')}
        </ConfirmDialog>
      )}
    </li>
  );
}

// The box to add one: a note (optional for ebooks) and the button.
function AddForm({ addLabel, placeholder, needsNote, busy, onAdd }) {
  const [text, setText] = useState('');
  const add = async (e) => {
    e.preventDefault();
    if (await onAdd(text.trim())) setText('');
  };
  return (
    <form className="flex flex-wrap items-end gap-2" onSubmit={add}>
      <label className="min-w-0 flex-1">
        <span className="block text-sm text-zinc-300">{needsNote ? t('Note') : t('Note (optional)')}</span>
        <input className="field w-full" maxLength={2000} value={text} placeholder={placeholder} onChange={(e) => setText(e.target.value)} />
      </label>
      <button type="submit" className="btn gap-2" disabled={busy}>
        <BookmarkIcon size={18} /> {addLabel}
      </button>
    </form>
  );
}

// The player's bookmarks: a fold like Chapters, with "Bookmark 12:34" for
// where it's playing. The note starts as the chapter's name.
export function AudioBookmarks({ itemId, time, chapterTitle, onJump, compact = false }) {
  const { items, error, busy, run, base } = useBookmarks('audio', itemId);
  const count = items ? items.length : 0;
  const add = (note) => run(() => api(base, { method: 'POST', body: { time, note: note || chapterTitle || t('Bookmark at {time}', { time: formatClock(time) }) } }));
  return (
    <details className={compact ? 'rounded-md border border-zinc-800 px-3' : 'card'}>
      <summary className={`cursor-pointer font-medium ${compact ? 'py-2.5' : ''}`}>{items ? t('Bookmarks ({count})', { count }) : t('Bookmarks')}</summary>
      <div className={`space-y-3 ${compact ? 'mb-2' : 'mt-3'}`}>
        <AddForm addLabel={t('Bookmark {time}', { time: formatClock(time) })} placeholder={chapterTitle || t('What happens here')} needsNote={false}
          busy={busy} onAdd={add} />
        {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        {items && items.length === 0 && (
          <p className="text-sm text-zinc-400">{t('No bookmarks yet. They show in Audiobookshelf’s own apps too.')}</p>
        )}
        {items && items.length > 0 && (
          <ul aria-label={t('Bookmarks')} className="max-h-72 overflow-y-auto">
            {items.map((b) => (
              <Row key={b.time} place={formatClock(b.time)} placeLabel={formatClock(b.time)} note={b.note} busy={busy} needsNote
                onJump={() => onJump(b.time)}
                onSave={(note) => run(() => api(base, { method: 'PUT', body: { time: b.time, note } }))}
                onRemove={() => run(() => api(`${base}?time=${encodeURIComponent(b.time)}`, { method: 'DELETE' }))} />
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function percent(fraction) {
  return `${Math.round((Number(fraction) || 0) * 100)}%`;
}

// The reader's bookmarks: a button in its top bar, opening a panel with
// "Bookmark this page" and the list. `place` is where the reader is now.
export function ReaderBookmarks({ itemId, place, onJump }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  const button = useRef(null);
  const { items, error, busy, run, base } = useBookmarks('ebook', itemId);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => box.current && !box.current.contains(e.target) && !dialogOpen() && setOpen(false);
    const onKey = (e) => {
      if (e.key !== 'Escape' || dialogOpen()) return;
      setOpen(false);
      if (button.current) button.current.focus();
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const here = items && place && items.some((b) => b.location === place.location);
  const add = (note) => run(() => api(base, {
    method: 'POST', body: { location: place.location, fraction: place.fraction, label: place.label || '', note },
  }));
  // A bookmark brought over from another app may not know how far in it is (0): no "0%" then.
  const name = (b) => (b.fraction > 0 ? `${b.label ? `${b.label}, ` : ''}${percent(b.fraction)}` : b.label || t('Bookmark'));
  return (
    <div ref={box} className="relative shrink-0">
      <button ref={button} type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-controls="reader-bookmarks"
        aria-label={here ? t('Bookmarks (this page is bookmarked)') : t('Bookmarks')} title={t('Bookmarks')}
        className={`inline-flex h-11 min-w-11 items-center justify-center rounded-md px-2 hover:bg-zinc-800 ${here ? 'text-sky-400' : 'text-zinc-200'}`}>
        <BookmarkIcon size={22} filled={here} />
      </button>
      {open && (
        <div id="reader-bookmarks" role="group" aria-label={t('Bookmarks')}
          className="absolute right-0 top-full z-50 mt-1 max-h-[calc(100dvh-5rem)] w-80 max-w-[calc(100vw-1.5rem)] space-y-3 overflow-y-auto overscroll-contain rounded-lg border border-zinc-800 bg-zinc-950 p-3 shadow-2xl">
          {place && place.location ? (
            <AddForm addLabel={here ? t('Save note') : t('Bookmark this page')} placeholder={place.label || t('Why this page')} needsNote={false}
              busy={busy} onAdd={add} />
          ) : (
            <p className="text-sm text-zinc-400">{t('Turn a page first, then bookmark it.')}</p>
          )}
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
          {items && items.length === 0 && <p className="text-sm text-zinc-400">{t('No bookmarks in this book yet.')}</p>}
          {items && items.length > 0 && (
            <ul aria-label={t('Bookmarks in this book')}>
              {items.map((b) => (
                <Row key={b.id} place={name(b)} placeLabel={name(b)} note={b.note} busy={busy} needsNote={false}
                  onJump={() => { setOpen(false); onJump(b); }}
                  onSave={(note) => run(() => api(`${base}/${b.id}`, { method: 'PUT', body: { note } }))}
                  onRemove={() => run(() => api(`${base}/${b.id}`, { method: 'DELETE' }))} />
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
