import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { api } from '../api.js';
import { rightToLeft, tapZone, useReaderSettings } from '../reader/settings.js';
import { THEMES } from '../reader/foliate.js';
import { useBars } from '../reader/bars.js';
import LooksButton, { FullScreenHelp, Tint } from '../components/LooksPanel.jsx';
import { FullScreenIcon } from '../components/icons.jsx';

const SAVE_AFTER_MS = 1000;
const SWIPE_PX = 50;

const FIT = {
  // Phones also have the top bar with the menu button.
  screen: 'max-h-[calc(100dvh-10rem)] max-w-full object-contain md:max-h-[calc(100dvh-7rem)]',
  width: 'w-full h-auto',
  height: 'h-[calc(100dvh-10rem)] w-auto max-w-none md:h-[calc(100dvh-7rem)]',
};
// In full screen the page has the whole screen.
const FIT_FULL = {
  screen: 'max-h-full max-w-full object-contain',
  width: 'w-full h-auto',
  height: 'h-full w-auto max-w-none',
};

export const pageUrl = (chapterId, page) => `/api/comics/chapters/${chapterId}/pages/${page}`;

export default function ComicReader() {
  const { chapterId } = useParams();
  const id = Number(chapterId);
  const navigate = useNavigate();
  const looks = useReaderSettings();
  const settings = looks.settings;
  const [chapter, setChapter] = useState(null);
  const [page, setPage] = useState(0);
  const [atEnd, setAtEnd] = useState(false);
  const { bars, setBars, toggle, hint } = useBars();
  const [error, setError] = useState(null);
  const pending = useRef(null); // { page, finished } not yet saved
  const timer = useRef(null);
  const swipe = useRef(null);

  const flush = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const body = pending.current;
    pending.current = null;
    if (body) api(`/comics/chapters/${id}/place`, { method: 'PUT', body }).catch(() => {});
  }, [id]);

  const saveSoon = useCallback(
    (body, now = false) => {
      pending.current = body;
      if (timer.current) clearTimeout(timer.current);
      timer.current = now ? null : setTimeout(flush, SAVE_AFTER_MS);
      if (now) flush();
    },
    [flush],
  );

  useEffect(() => {
    let live = true;
    setChapter(null);
    setAtEnd(false);
    setError(null);
    api(`/comics/chapters/${id}`)
      .then((c) => {
        if (!live) return;
        const place = c.place;
        setPage(place && !place.finished ? Math.min(place.page, Math.max(c.pages - 1, 0)) : 0);
        setChapter(c);
      })
      .catch((e) => live && setError(e.message));
    return () => {
      live = false;
      flush();
    };
  }, [id, flush]);

  // Fetch the next pages ahead, so turning is instant.
  useEffect(() => {
    if (!chapter) return;
    for (let p = page + 1; p <= Math.min(page + 2, chapter.pages - 1); p += 1) {
      const img = new Image();
      img.src = pageUrl(id, p);
    }
  }, [chapter, page, id]);

  const go = useCallback(
    (delta) => {
      if (!chapter) return;
      const last = Math.max(chapter.pages - 1, 0);
      if (atEnd) {
        if (delta < 0) setAtEnd(false);
        return;
      }
      const next = page + delta;
      if (next > last) {
        setAtEnd(true);
        saveSoon({ page: last, finished: true }, true);
        return;
      }
      if (next < 0) return;
      setPage(next);
      saveSoon({ page: next });
    },
    [chapter, page, atEnd, saveSoon],
  );

  const rtl = chapter ? rightToLeft(settings.comic_direction, chapter.manga) : false;

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'ArrowRight') go(rtl ? -1 : 1);
      else if (e.key === 'ArrowLeft') go(rtl ? 1 : -1);
      else if (e.key === ' ' || e.key === 'PageDown') go(1);
      else if (e.key === 'PageUp') go(-1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [go, rtl]);

  const onPointerDown = (e) => {
    swipe.current = { x: e.clientX, y: e.clientY };
  };
  const onPointerUp = (e) => {
    const start = swipe.current;
    if (!start) return;
    const dx = e.clientX - start.x;
    if (Math.abs(dx) > SWIPE_PX && Math.abs(dx) > Math.abs(e.clientY - start.y)) {
      swipe.current = 'swiped';
      // Swiping left shows the next page in left-to-right books.
      go((dx < 0) !== rtl ? 1 : -1);
    } else {
      swipe.current = null;
    }
  };
  const onClick = (e) => {
    if (swipe.current === 'swiped') {
      swipe.current = null;
      return;
    }
    const box = e.currentTarget.getBoundingClientRect();
    const zone = tapZone(e.clientX - box.left, box.width, rtl);
    if (zone === 'menu') toggle();
    else go(zone === 'forward' ? 1 : -1);
  };

  if (error) return <p role="alert" className="text-sm text-red-400">{error}</p>;
  if (!chapter) return <p className="text-sm text-zinc-400">Loading…</p>;

  return (
    <div className="space-y-2">
      {bars && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <Link to={`/comics/series/${chapter.series_link || chapter.series_id}`} className="text-sky-400 hover:underline">
            ← {chapter.series_name}
          </Link>
          <span className="text-zinc-300">{chapter.title}</span>
          <span className="ml-auto text-zinc-400" aria-live="polite">
            Page {page + 1} of {chapter.pages}
          </span>
          <button type="button" aria-label="Full screen" title="Full screen" onClick={() => setBars(false)}
            className="inline-flex h-11 min-w-11 items-center justify-center rounded-md text-zinc-200 hover:bg-zinc-800">
            <FullScreenIcon size={22} />
          </button>
          <LooksButton looks={looks} kind="comic" onFullScreen={() => setBars(false)} />
        </div>
      )}
      {/* The theme colours the space around the page; Warmth and Dim lie over
          it all. The art itself keeps its colours. */}
      <div className={bars ? 'relative' : 'reader-full'} style={{ background: (THEMES[settings.theme] || THEMES.dark).bg }}>
        <div className={`relative flex cursor-pointer select-none justify-center overflow-auto rounded-sm ${bars ? 'min-h-[50vh] items-start' : 'h-full items-center'}`}
          data-testid="comic-page" onClick={onClick} onPointerDown={onPointerDown} onPointerUp={onPointerUp}
          style={{ background: (THEMES[settings.theme] || THEMES.dark).bg }}
          title="Tap the sides to turn the page, the middle to show or hide the bars">
          {atEnd ? (
            <div className="card my-10 space-y-3 text-center">
              <p className="font-medium">You finished {chapter.title}.</p>
              <div className="flex flex-wrap justify-center gap-2">
                {chapter.next_id && (
                  <button type="button" className="btn"
                    onClick={(e) => { e.stopPropagation(); navigate(`/comics/read/${chapter.next_id}`); }}>
                    Next issue
                  </button>
                )}
                <Link className="btn-quiet" to={`/comics/series/${chapter.series_link || chapter.series_id}`} onClick={(e) => e.stopPropagation()}>
                  Back to the series
                </Link>
              </div>
            </div>
          ) : (
            <img src={pageUrl(id, page)} alt={`Page ${page + 1}`}
              className={`${(bars ? FIT : FIT_FULL)[settings.comic_fit] || (bars ? FIT : FIT_FULL).screen} rounded-xs`}
              draggable={false} />
          )}
        </div>
        <Tint warmth={settings.warmth} dim={settings.dim} />
        {!bars && <FullScreenHelp hint={hint} onLeave={() => setBars(true)} />}
      </div>
      {bars && (
        <div className="flex items-center gap-3" dir={rtl ? 'rtl' : 'ltr'}>
          <input type="range" className="h-11 min-w-0 flex-1 accent-sky-500" aria-label="Page" min={0}
            max={Math.max(chapter.pages - 1, 0)} value={page}
            onChange={(e) => {
              const p = Number(e.target.value);
              setAtEnd(false);
              setPage(p);
              saveSoon({ page: p });
            }} />
          {chapter.previous_id && (
            <Link className="btn-quiet shrink-0" to={`/comics/read/${chapter.previous_id}`} aria-label="Previous issue">
              <span aria-hidden="true">‹ <span className="hidden sm:inline">Previous issue</span><span className="sm:hidden">Prev</span></span>
            </Link>
          )}
          {chapter.next_id && (
            <Link className="btn-quiet shrink-0" to={`/comics/read/${chapter.next_id}`} aria-label="Next issue">
              <span aria-hidden="true"><span className="hidden sm:inline">Next issue</span><span className="sm:hidden">Next</span> ›</span>
            </Link>
          )}
        </div>
      )}
    </div>
  );
}
