import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { useReaderSettings } from '../reader/settings.js';
import { THEMES, bookStyles, layoutAttributes, loadFoliate, pdfPlace, startAt } from '../reader/foliate.js';
import { LIMITS, OpenError, openProblem, sizeInWords, watchReaderErrors, withLimit } from '../reader/opening.js';
import { inApp } from '../inApp.js';
import { useBars } from '../reader/bars.js';
import { blockScriptFiles, outsideLink } from '../reader/safety.js';
import LooksButton, { FullScreenHelp, Tint } from '../components/LooksPanel.jsx';
import { ReaderBookmarks } from '../components/Bookmarks.jsx';
import { FullScreenIcon, LeftIcon, RightIcon } from '../components/icons.jsx';
import { withBase } from '../base.js';
import { t } from '../i18n.js';

const SAVE_AFTER_MS = 2000;
// How far a finger must move sideways (in CSS pixels) for a swipe to turn the page.
export const SWIPE_PX = 30;
// A touch that moves less than this and lifts within TAP_MS is a tap.
const TAP_PX = 10;
const TAP_MS = 400;

// A tap on the book's own page (the middle: the sides have their own tap
// areas) shows or hides the bars, unless it's on a link or ends a selection.
export function watchTaps(doc, onTap) {
  let start = null;
  doc.addEventListener('touchstart', (e) => {
    const t = e.changedTouches[0];
    start = t && e.touches.length === 1 ? { x: t.screenX, y: t.screenY, at: Date.now() } : null;
  }, { passive: true });
  doc.addEventListener('touchend', (e) => {
    const from = start;
    const t = e.changedTouches[0];
    start = null;
    if (!from || !t) return;
    if (Math.abs(t.screenX - from.x) > TAP_PX || Math.abs(t.screenY - from.y) > TAP_PX || Date.now() - from.at > TAP_MS) return;
    if (e.target && e.target.closest && e.target.closest('a')) return;
    const selection = doc.getSelection && doc.getSelection();
    if (selection && !selection.isCollapsed) return;
    onTap();
  }, { passive: true });
}

function flatToc(items, depth = 0, out = []) {
  for (const item of items || []) {
    if (item.href) out.push({ label: `${' '.repeat(depth)}${(item.label || '').trim() || t('Untitled')}`, href: item.href });
    flatToc(item.subitems, depth + 1, out);
  }
  return out;
}

export default function Reader() {
  const { id } = useParams();
  const looks = useReaderSettings();
  const settings = looks.settings;
  const box = useRef(null);
  const viewRef = useRef(null);
  const pending = useRef(null);
  const timer = useRef(null);
  const [book, setBook] = useState(null);
  const [fraction, setFraction] = useState(0);
  const [chapter, setChapter] = useState('');
  // Where the reader is, for "Bookmark this page".
  const [place, setPlace] = useState(null);
  const [toc, setToc] = useState([]);
  const [fixed, setFixed] = useState(false);
  const [rtl, setRtl] = useState(false);
  const swipe = useRef(null);
  const { bars, setBars, toggle, hint } = useBars();
  const toggleRef = useRef(toggle);
  useEffect(() => {
    toggleRef.current = toggle;
  }, [toggle]);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(null);
  const [stage, setStage] = useState(() => t('Opening the book…'));
  const [note, setNote] = useState(null);

  const flush = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const body = pending.current;
    pending.current = null;
    if (body) api(`/items/${id}/reading`, { method: 'PUT', body }).catch(() => {});
  }, [id]);

  const remember = useCallback(
    (place) => {
      if (!place.location) return;
      pending.current = { location: place.location, fraction: Math.min(1, Math.max(0, place.fraction || 0)) };
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(flush, SAVE_AFTER_MS);
    },
    [flush],
  );

  // Open the book, one step at a time, each with a time limit (reader/opening.js).
  useEffect(() => {
    let live = true;
    let view = null;
    const errors = watchReaderErrors();
    // A step's wait also ends when foliate-js reports an error to the browser.
    const step = (words, promise, limit, tooSlow) => {
      if (live) setStage(words);
      return withLimit(Promise.race([promise, errors.failed]), limit, tooSlow);
    };
    (async () => {
      try {
        const [item, place] = await withLimit(
          Promise.all([api(`/items/${id}`), api(`/items/${id}/reading`)]),
          LIMITS.details,
          t('Bookend didn’t answer in time. Please try again.'),
        );
        if (!live) return;
        setBook(item);
        if (!item.ebook || !item.ebook.readable) throw new Error(t('This book has no ebook Bookend can open.'));
        try {
          await step(t('Loading the reader…'), loadFoliate(), LIMITS.reader, t('the reader took too long to load'));
        } catch (e) {
          throw new Error(e instanceof OpenError ? t('The reader took too long to load. Please try again.') : t('The ebook reader isn’t on this server yet.'), { cause: e });
        }
        const size = sizeInWords(item.ebook.size);
        const file = await step(
          size ? t('Getting the book ({size})…', { size }) : t('Getting the book…'),
          (async () => {
            const res = await fetch(withBase(`/api/items/${id}/ebook`), { credentials: 'same-origin' });
            if (!res.ok) throw new Error(t('Couldn’t get the book’s file ({status}).', { status: res.status }));
            return new File([await res.blob()], `book.${item.ebook.format || 'epub'}`);
          })(),
          LIMITS.file,
          t('Getting the book took too long. Check your connection and try again.'),
        );
        if (!live) return;
        view = document.createElement('foliate-view');
        view.className = 'block h-full w-full';
        // Each page of the book as it loads: a tap in the middle shows or hides the bars.
        view.addEventListener('load', (e) => e.detail && e.detail.doc && watchTaps(e.detail.doc, () => toggleRef.current()));
        // A link to another site: on its own, http(s) only, with no way back to this page.
        view.addEventListener('external-link', (e) => {
          e.preventDefault();
          const url = outsideLink(e.detail && e.detail.href_);
          if (url) window.open(url, '_blank', 'noopener,noreferrer');
        });
        box.current.append(view);
        viewRef.current = view;
        try {
          await step(t('Opening the book…'), view.open(file), LIMITS.open, t('reading the file took too long'));
        } catch (e) {
          throw new Error(openProblem(t('reading the file'), e), { cause: e });
        }
        if (!live) return;
        // None of the book's own scripts, before its first page loads (reader/safety.js).
        if (view.book && view.book.transformTarget) blockScriptFiles(view.book.transformTarget);
        const isFixed = Boolean(view.isFixedLayout);
        setFixed(isFixed);
        setRtl(Boolean(view.book && view.book.dir === 'rtl'));
        setToc(flatToc(view.book && view.book.toc));
        if (isFixed) {
          const pages = (view.book.sections || []).length;
          view.renderer.addEventListener('relocate', (e) => {
            const p = pdfPlace(e.detail.index, pages);
            setFraction(p.fraction);
            setPlace({ ...p, label: t('Page {n}', { n: p.location }) });
            remember(p);
          });
        } else {
          view.addEventListener('relocate', (e) => {
            const d = e.detail || {};
            setFraction(d.fraction || 0);
            setChapter((d.tocItem && d.tocItem.label) || '');
            if (d.cfi) setPlace({ location: d.cfi, fraction: d.fraction || 0, label: ((d.tocItem && d.tocItem.label) || '').trim() });
            remember({ location: d.cfi, fraction: d.fraction });
          });
        }
        const lastLocation = startAt(place, isFixed);
        let lost = false;
        if (lastLocation !== null) {
          try {
            await step(t('Finding your place…'), view.init({ lastLocation }), LIMITS.place, t('finding the place took too long'));
          } catch {
            // A place saved by another reader may not be found here: start at the beginning instead.
            lost = true;
          }
        }
        if (lastLocation === null || lost) {
          try {
            await step(t('Opening the book…'), view.init({ showTextStart: true }), LIMITS.start, t('showing the first page took too long'));
          } catch (e) {
            throw new Error(openProblem(t('showing the first page'), e), { cause: e });
          }
        }
        if (!live) return;
        if (lost) setNote(t('Couldn’t find your place, so the book opened at the start.'));
        setReady(true);
      } catch (e) {
        if (live) setError(e.message);
      } finally {
        errors.stop();
      }
    })();
    const onHide = () => document.visibilityState === 'hidden' && flush();
    document.addEventListener('visibilitychange', onHide);
    return () => {
      live = false;
      errors.stop();
      document.removeEventListener('visibilitychange', onHide);
      flush();
      if (view) {
        view.close?.();
        view.remove();
      }
      viewRef.current = null;
    };
  }, [id, flush, remember]);

  // How the book looks, from Settings and the reader's gear. Compared as text, so
  // moving the Warmth or Dim slider doesn't lay the book out again.
  const css = bookStyles(settings);
  const attributes = JSON.stringify(layoutAttributes(settings));
  useEffect(() => {
    const view = viewRef.current;
    if (!ready || !view || fixed || !view.renderer) return;
    for (const [name, value] of Object.entries(JSON.parse(attributes))) view.renderer.setAttribute(name, value);
    view.renderer.setStyles?.(css);
  }, [ready, fixed, css, attributes]);

  useEffect(() => {
    const onKey = (e) => {
      const view = viewRef.current;
      if (!view) return;
      if (e.key === 'ArrowLeft') view.goLeft();
      else if (e.key === 'ArrowRight') view.goRight();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const theme = THEMES[settings.theme] || THEMES.dark;
  const paged = fixed || settings.layout !== 'scroll';
  const turn = (side) => viewRef.current && (side === 'left' ? viewRef.current.goLeft() : viewRef.current.goRight());
  // A swipe that starts on the tap areas at the sides (they lie over the
  // book, so its own swipe never sees it) turns the page too: swiping left
  // shows the page to the right. Inside the book, foliate turns it.
  const onTouchStart = (e) => {
    const t = e.changedTouches[0];
    swipe.current = t ? { x: t.clientX, y: t.clientY } : null;
  };
  const onTouchEnd = (e) => {
    const from = swipe.current;
    const t = e.changedTouches[0];
    swipe.current = null;
    if (!from || !t || !paged) return;
    const dx = t.clientX - from.x;
    if (Math.abs(dx) < SWIPE_PX || Math.abs(dx) <= Math.abs(t.clientY - from.y)) return;
    e.preventDefault(); // a swipe, not a tap
    turn(dx < 0 ? 'right' : 'left');
  };
  // The page buttons under the book: left and right as on screen, named for
  // where they go (a right-to-left book goes forward to the left).
  const leftName = rtl ? t('Next page') : t('Previous page');
  const rightName = rtl ? t('Previous page') : t('Next page');

  const full = () => setBars(false);
  // A bookmark: a page number in a PDF or comic book, a CFI in an EPUB.
  const jumpTo = (b) => {
    const view = viewRef.current;
    if (!view) return;
    const target = startAt(b, fixed);
    if (target !== null) view.goTo(target);
  };
  return (
    <div className="space-y-2">
      {/* The book's name is the page's heading (and the tab's title), for screen readers. */}
      <h1 className="sr-only">{book ? book.title : t('Book')}</h1>
      {bars && (
        <div className="flex items-center gap-x-1 text-sm">
          {/* In the phone apps, the app's own bar has Back and the title. */}
          {!inApp() && (
            <Link to={`/book/${id}`} className="mr-2 min-w-0 truncate text-sky-400 hover:underline">← {book ? book.title : t('Book')}</Link>
          )}
          {chapter && <span className="hidden min-w-0 truncate text-zinc-400 sm:block">{chapter}</span>}
          {ready && <span className="ml-auto mr-1 shrink-0 text-zinc-400" aria-live="polite">{Math.round(fraction * 100)}%</span>}
          {ready && (
            <button type="button" aria-label={t('Full screen')} title={t('Full screen')} onClick={full}
              className="inline-flex h-11 min-w-11 items-center justify-center rounded-md text-zinc-200 hover:bg-zinc-800">
              <FullScreenIcon size={22} />
            </button>
          )}
          {ready && <ReaderBookmarks key={id} itemId={id} place={place} onJump={jumpTo} />}
          <span className={ready ? '' : 'ml-auto'}>
            <LooksButton looks={looks} kind={fixed ? 'fixed' : 'book'} onFullScreen={ready ? full : undefined} />
          </span>
        </div>
      )}
      {error && (
        <div role="alert" className="space-y-2 text-sm text-red-400">
          <p>{error}</p>
          <button type="button" className="btn" onClick={() => window.location.reload()}>{t('Try again')}</button>
        </div>
      )}
      {!ready && !error && <p className="text-sm text-zinc-400" aria-live="polite">{stage}</p>}
      {note && <p className="text-sm text-amber-300" aria-live="polite">{note}</p>}
      {/* Full screen: the book fills the screen, inside its rounded corners and the notch. */}
      <div className={bars ? 'reader-height relative overflow-hidden rounded-sm' : 'reader-full'} style={{ background: theme.bg }}
        onTouchStart={onTouchStart} onTouchEnd={onTouchEnd} data-testid="book-area">
        <div ref={box} className="h-full w-full" data-testid="book" />
        {!bars && <FullScreenHelp hint={hint} onLeave={() => setBars(true)} />}
        {ready && paged && (
          <>
            {/* Tap the sides to turn the page; the buttons below say so for screen readers and keyboards. */}
            <div aria-hidden="true" data-testid="tap-left" onClick={() => turn('left')}
              className="absolute inset-y-0 left-0 w-1/4 md:w-[12%]" />
            <div aria-hidden="true" data-testid="tap-right" onClick={() => turn('right')}
              className="absolute inset-y-0 right-0 w-1/4 md:w-[12%]" />
          </>
        )}
        <Tint warmth={settings.warmth} dim={settings.dim} />
      </div>
      {ready && bars && (
        <div className="reader-bar flex items-center gap-2">
          {paged && (
            <button type="button" className="btn-quiet min-w-11 shrink-0 text-xl" aria-label={leftName} onClick={() => turn('left')}>
              <LeftIcon size={24} />
            </button>
          )}
          {/* On a computer, a bar to jump anywhere; on phones the page buttons take its place. */}
          {!inApp() && (
            <input type="range" className="hidden h-11 min-w-32 flex-1 accent-sky-500 md:block" aria-label={t('Place in the book')} min={0}
              max={1} step={0.001} value={fraction} onChange={(e) => viewRef.current.goToFraction(Number(e.target.value))} />
          )}
          {toc.length > 0 ? (
            <select className="field min-w-0 flex-1 md:w-auto md:max-w-[40%] md:flex-none" aria-label={t('Chapters')} value=""
              onChange={(e) => e.target.value && viewRef.current.goTo(e.target.value)}>
              <option value="">{t('Chapters…')}</option>
              {toc.map((entry, i) => <option key={`${entry.href}-${i}`} value={entry.href}>{entry.label}</option>)}
            </select>
          ) : (
            <span className="flex-1" />
          )}
          {paged && (
            <button type="button" className="btn-quiet min-w-11 shrink-0 text-xl" aria-label={rightName} onClick={() => turn('right')}>
              <RightIcon size={24} />
            </button>
          )}
        </div>
      )}
    </div>
  );
}
