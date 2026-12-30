import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { api } from '../api.js';
import { rightToLeft, saveSeriesDirection, tapZone, useReaderSettings } from '../reader/settings.js';
import { THEMES } from '../reader/foliate.js';
import { useBars } from '../reader/bars.js';
import LooksButton, { FullScreenHelp, Tint } from '../components/LooksPanel.jsx';
import { FullScreenIcon, LeftIcon, RightIcon } from '../components/icons.jsx';
import {
  clampZoom, isWide, MOST_ZOOM, NO_ZOOM, showTwo, spreadIndexOf, spreadsFor, useWindowSize, zoomAt,
} from '../reader/spreads.js';
import { withBase } from '../base.js';
import { issueDate } from './Comics.jsx';
import {
  dragAxis, dragOffset, edgeTurn, flickTurn, makeTracker, scrollEdges, slideMs, zoomEdges,
} from '../reader/flick.js';
import { useShoulderButtons } from '../reader/gamepad.js';
import { inApp, tellApp } from '../inApp.js';
import { Loading, Problem } from '../components/States.jsx';
import { t } from '../i18n.js';

const SAVE_AFTER_MS = 1000;
const DOUBLE_TAP_MS = 300;
// A tap in the middle waits this long, in case it's the first of a double tap (zoom).
const MENU_WAIT_MS = 250;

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
// Two pages side by side: each gets half the width.
const FIT_TWO = {
  screen: 'max-h-[calc(100dvh-10rem)] max-w-[50%] min-w-0 object-contain md:max-h-[calc(100dvh-7rem)]',
  width: 'w-1/2 min-w-0 h-auto',
  height: FIT.height,
};
const FIT_TWO_FULL = {
  screen: 'max-h-full max-w-[50%] min-w-0 object-contain',
  width: 'w-1/2 min-w-0 h-auto',
  height: FIT_FULL.height,
};

function fitClass(fit, bars, two) {
  const table = two ? (bars ? FIT_TWO : FIT_TWO_FULL) : bars ? FIT : FIT_FULL;
  return table[fit] || table.screen;
}

// iPhones: holding a finger on a page would bring up the picture's menu or
// start dragging the picture, which ends the swipe.
const NO_HOLD = '[-webkit-touch-callout:none] [-webkit-user-drag:none]';

export const pageUrl = (chapterId, page) => withBase(`/api/comics/chapters/${chapterId}/pages/${page}`);

const now = () => (typeof performance !== 'undefined' ? performance.now() : Date.now());

function reducedMotion() {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

// Keys typed into a box (the page slider, a search) aren't page turns.
function typing(target) {
  return Boolean(target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName)));
}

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
  const [orderProblem, setOrderProblem] = useState(null);
  const pending = useRef(null); // { page, finished } not yet saved
  const timer = useRef(null);
  const size = useWindowSize();
  const [wide, setWide] = useState(() => new Set()); // pages known to be wide
  const [zoom, setZoom] = useState(NO_ZOOM);
  const area = useRef(null);
  const zoomBox = useRef(null); // what zooming scales
  const pointers = useRef(new Map());
  const gesture = useRef(null);
  const quiet = useRef(false); // a pinch, pan or swipe just ended: the click that follows isn't a tap
  const lastTap = useRef(0);
  const menuTimer = useRef(null);
  const frame = useRef(null); // holds the page and the pages either side of it
  const tracker = useRef(null); // the finger's speed
  // How far the page has been pulled sideways, and how long it takes to get
  // there (0: with the finger).
  const [slide, setSlide] = useState({ x: 0, ms: 0 });
  const slideX = useRef(0);
  const finishing = useRef(null); // { turn, timer }: a turn sliding into place
  const goRef = useRef(null);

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

  // Another chapter starts afresh. Object.is compares the way the load below
  // does: an address that isn't a number gives NaN, which isn't === itself.
  const [openId, setOpenId] = useState(id);
  if (!Object.is(openId, id)) {
    setOpenId(id);
    setChapter(null);
    setAtEnd(false);
    setError(null);
  }

  useEffect(() => {
    let live = true;
    api(`/comics/chapters/${id}`)
      .then((c) => {
        if (!live) return;
        const place = c.place;
        setWide(new Set());
        setZoom(NO_ZOOM);
        setPage(place && !place.finished ? Math.min(place.page, Math.max(c.pages - 1, 0)) : 0);
        setChapter(c);
      })
      .catch((e) => live && setError(e));
    return () => {
      live = false;
      flush();
    };
  }, [id, flush]);

  const noteWide = useCallback((p, img) => {
    if (isWide(img)) setWide((w) => (w.has(p) ? w : new Set(w).add(p)));
  }, []);

  const two = chapter ? showTwo(settings.comic_spread, size.width, size.height) : false;
  const spreads = useMemo(() => spreadsFor(chapter ? chapter.pages : 0, wide, two), [chapter, wide, two]);
  const shown = spreads[spreadIndexOf(spreads, page)] || [page];

  // Fetch and decode the pages either side ahead, so a turn shows the new page
  // at once (and so a wide page is known before it's reached, to show it alone).
  useEffect(() => {
    if (!chapter) return undefined;
    const loads = [];
    const from = Math.max(page - (two ? 2 : 1), 0);
    const to = Math.min(page + (two ? 4 : 2), chapter.pages - 1);
    for (let p = from; p <= to; p += 1) {
      if (p === page) continue;
      const img = new Image();
      img.onload = () => noteWide(p, img);
      img.src = pageUrl(id, p);
      if (typeof img.decode === 'function') img.decode().catch(() => {});
      loads.push(img);
    }
    return () => loads.forEach((img) => { img.onload = null; });
  }, [chapter, page, id, two, noteWide]);

  const turnTo = useCallback((p) => {
    setPage(p);
    setZoom(NO_ZOOM);
    saveSoon({ page: p });
  }, [saveSoon]);

  const go = useCallback(
    (delta) => {
      if (!chapter || !looks.loaded) return;
      const last = Math.max(chapter.pages - 1, 0);
      if (atEnd) {
        if (delta < 0) setAtEnd(false);
        return;
      }
      const next = spreadIndexOf(spreads, page) + delta;
      if (next >= spreads.length) {
        setAtEnd(true);
        setZoom(NO_ZOOM);
        saveSoon({ page: last, finished: true }, true);
        return;
      }
      if (next < 0) return;
      turnTo(spreads[next][0]);
    },
    [chapter, looks.loaded, page, atEnd, spreads, saveSoon, turnTo],
  );
  useEffect(() => {
    goRef.current = go;
  });

  const index = atEnd ? spreads.length : spreadIndexOf(spreads, page);
  const canBack = index > 0;
  const canForward = !atEnd;

  const slideTo = useCallback((x, ms) => {
    slideX.current = x;
    setSlide({ x, ms });
  }, []);

  // The slide into the next page is over: show it there, with nothing moved.
  const finishTurn = useCallback(() => {
    const f = finishing.current;
    if (!f) return;
    clearTimeout(f.timer);
    finishing.current = null;
    slideTo(0, 0);
    goRef.current(f.turn);
  }, [slideTo]);
  useEffect(() => () => {
    if (finishing.current) clearTimeout(finishing.current.timer);
  }, []);

  // Zoom around a point on the screen, or the middle of the page.
  const zoomTo = useCallback((scale, clientX, clientY) => {
    const box = zoomBox.current;
    if (!box) return;
    const r = box.getBoundingClientRect();
    const w = box.offsetWidth;
    const h = box.offsetHeight;
    setZoom((z) => zoomAt(z, scale(z), clientX === undefined ? w / 2 : clientX - r.left + z.x,
      clientY === undefined ? h / 2 : clientY - r.top + z.y, w, h));
  }, []);

  useEffect(() => () => clearTimeout(menuTimer.current), []);

  // Ctrl + mouse wheel (and a laptop's two-finger pinch) zooms.
  useEffect(() => {
    const el = area.current;
    if (!el) return undefined;
    const onWheel = (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      zoomTo((z) => z.scale * Math.exp(-e.deltaY / 200), e.clientX, e.clientY);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [chapter, zoomTo]);

  const rtl = chapter ? rightToLeft(settings.comic_direction, chapter.manga, chapter.direction) : false;
  // This series' own page order, from the settings panel: kept with the account.
  const series = chapter && typeof chapter.series_id === 'number'
    ? {
        value: chapter.direction || 'auto',
        onChange: (direction) => {
          const before = chapter.direction || 'auto';
          setChapter((c) => (c ? { ...c, direction } : c));
          setOrderProblem(null);
          saveSeriesDirection(chapter.series_id, direction).catch((e) => {
            setChapter((c) => (c ? { ...c, direction: before } : c));
            setOrderProblem(t("The page order wasn't saved: {problem}", { problem: e.message }));
          });
        },
      }
    : null;

  // A new page starts at its top (and, right to left, at its right).
  useLayoutEffect(() => {
    const el = area.current;
    if (!el) return;
    el.scrollTop = 0;
    el.scrollLeft = rtl ? el.scrollWidth : 0;
  }, [page, atEnd, rtl]);

  // Arrow keys turn the way they point; Space, Page Down and Page Up go by
  // reading order. A handheld's d-pad arrives as arrow keys.
  useEffect(() => {
    const onKey = (e) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
      let turn = 0;
      if (e.key === 'ArrowRight') turn = rtl ? -1 : 1;
      else if (e.key === 'ArrowLeft') turn = rtl ? 1 : -1;
      else if (e.key === 'PageDown') turn = 1;
      else if (e.key === 'PageUp') turn = -1;
      else if (e.key === ' ' && !/^(BUTTON|A)$/.test(e.target && e.target.tagName)) turn = e.shiftKey ? -1 : 1;
      if (turn) {
        // Also keeps the page from scrolling, and Android's web view from
        // moving its focus away.
        e.preventDefault();
        go(turn);
        return;
      }
      if (e.key === '+' || e.key === '=') zoomTo((z) => z.scale * 1.5);
      else if (e.key === '-') zoomTo((z) => z.scale / 1.5);
      else if (e.key === '0') setZoom(NO_ZOOM);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [go, rtl, zoomTo]);

  // A controller's shoulder buttons turn like the arrow on their side.
  useShoulderButtons((side) => go((side === 'right') !== rtl ? 1 : -1));

  // Inside the phone apps: the app stops its own swipe-back while comics turn
  // with swipes, and sends the handheld's buttons to the page.
  useEffect(() => {
    tellApp({ pageTurns: true });
    return () => tellApp({ pageTurns: false });
  }, []);

  // The phone apps' page view zooms the whole page with a pinch (iPhones obey
  // the page's limits), and then swipes move that about instead of turning:
  // while a comic is open there, only the reader's own zoom works.
  useEffect(() => {
    const meta = inApp() ? document.querySelector('meta[name="viewport"]') : null;
    if (!meta) return undefined;
    const was = meta.getAttribute('content') || '';
    meta.setAttribute('content', `${was ? `${was}, ` : ''}maximum-scale=1, user-scalable=no`);
    return () => meta.setAttribute('content', was);
  }, []);

  const frameWidth = () => (frame.current && frame.current.clientWidth) || (area.current && area.current.clientWidth) || 0;

  // Slide the rest of the way to the next or previous page, then turn.
  const startTurn = (turn, speed) => {
    const w = frameWidth();
    if (!w || reducedMotion()) {
      slideTo(0, 0);
      go(turn);
      return;
    }
    const target = (turn === 1) !== rtl ? -w : w;
    const ms = slideMs(target - slideX.current, speed);
    slideTo(target, ms);
    finishing.current = { turn, timer: setTimeout(finishTurn, ms + 50) };
  };
  const slideBack = (speed) => {
    if (slideX.current) slideTo(0, slideMs(slideX.current, speed));
  };
  const hold = (e) => {
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // Not every browser lets a page hold on to a finger.
    }
  };

  // One finger: pulls the page sideways to turn it (see reader/flick.js), or
  // moves about a zoomed page or one wider than the screen. Two fingers pinch
  // to zoom.
  const onPointerDown = (e) => {
    if (finishing.current) finishTurn();
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const list = [...pointers.current.values()];
    if (list.length === 1) {
      quiet.current = false;
      tracker.current = makeTracker();
    }
    tracker.current.add(e.clientX, e.clientY, now());
    if (list.length > 2) return;
    const box = zoomBox.current;
    const el = area.current;
    if (list.length === 2) {
      if (!box) return;
      if (slideX.current) slideTo(0, 0);
      const r = box.getBoundingClientRect();
      const origin = { x: r.left - zoom.x, y: r.top - zoom.y };
      const [a, b] = list;
      gesture.current = {
        kind: 'pinch', origin, zoom0: zoom, dist0: Math.hypot(a.x - b.x, a.y - b.y) || 1,
        mid0: { x: (a.x + b.x) / 2 - origin.x, y: (a.y + b.y) / 2 - origin.y },
      };
      clearTimeout(menuTimer.current);
      menuTimer.current = null;
      hold(e);
      return;
    }
    const start = { x: e.clientX, y: e.clientY };
    if (zoom.scale > 1 && box) {
      gesture.current = { kind: 'pan', start, zoom0: zoom, axis: null, moved: false, ...zoomEdges(zoom, box.offsetWidth) };
    } else if (el && el.scrollWidth > el.clientWidth + 1) {
      gesture.current = { kind: 'scroll', start, left0: el.scrollLeft, axis: null, moved: false, ...scrollEdges(el) };
    } else {
      gesture.current = { kind: 'swipe', start, axis: null, moved: false };
    }
  };
  const onPointerMove = (e) => {
    if (!pointers.current.has(e.pointerId)) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (tracker.current) tracker.current.add(e.clientX, e.clientY, now());
    const g = gesture.current;
    if (!g) return;
    const box = zoomBox.current;
    if (g.kind === 'pinch') {
      const list = [...pointers.current.values()];
      if (list.length < 2 || !box) return;
      const [a, b] = list;
      const scale = Math.min(MOST_ZOOM, Math.max(1, (g.zoom0.scale * (Math.hypot(a.x - b.x, a.y - b.y) || 1)) / g.dist0));
      const mid = { x: (a.x + b.x) / 2 - g.origin.x, y: (a.y + b.y) / 2 - g.origin.y };
      const cx = (g.mid0.x - g.zoom0.x) / g.zoom0.scale;
      const cy = (g.mid0.y - g.zoom0.y) / g.zoom0.scale;
      setZoom(clampZoom({ scale, x: mid.x - cx * scale, y: mid.y - cy * scale }, box.offsetWidth, box.offsetHeight));
      return;
    }
    const dx = e.clientX - g.start.x;
    const dy = e.clientY - g.start.y;
    if (!g.axis) {
      g.axis = dragAxis(dx, dy);
      if (!g.axis) return;
      g.moved = true;
      hold(e);
    }
    if (g.kind === 'pan') {
      if (box) setZoom(clampZoom({ scale: g.zoom0.scale, x: g.zoom0.x + dx, y: g.zoom0.y + dy }, box.offsetWidth, box.offsetHeight));
    } else if (g.kind === 'scroll') {
      if (g.axis === 'x' && area.current) area.current.scrollLeft = g.left0 - dx;
    } else if (g.axis === 'x') {
      slideTo(dragOffset(dx, { canBack, canForward, rtl }), 0);
    }
  };
  const onPointerEnd = (e) => {
    if (!pointers.current.delete(e.pointerId)) return;
    const cancelled = e.type === 'pointercancel';
    if (tracker.current && !cancelled) tracker.current.add(e.clientX, e.clientY, now());
    const g = gesture.current;
    if (!g) return;
    if (g.kind === 'pinch') {
      quiet.current = true;
      if (pointers.current.size < 2) gesture.current = null;
      return;
    }
    gesture.current = null;
    if (g.moved) quiet.current = true;
    if (cancelled || g.axis !== 'x') {
      slideBack(0);
      return;
    }
    const dx = e.clientX - g.start.x;
    const { vx } = tracker.current ? tracker.current.velocity() : { vx: 0 };
    const width = frameWidth();
    if (g.kind === 'swipe') {
      const turn = flickTurn({ dx, vx, width, rtl });
      if (turn && (turn === 1 ? canForward : canBack)) startTurn(turn, vx);
      else slideBack(vx);
      return;
    }
    // Zoomed in, or a wide page: turn only from the edge pulled past.
    const turn = edgeTurn({ dx, vx, width, rtl, atLeft: g.atLeft, atRight: g.atRight });
    if (turn) go(turn);
  };
  // A tap on the sides turns the page, in the middle shows or hides the bars.
  // A double tap in the middle zooms in; zoomed in, a double tap zooms out.
  const onClick = (e) => {
    if (quiet.current) {
      quiet.current = false;
      return;
    }
    if (zoom.scale > 1) {
      const now = Date.now();
      if (now - lastTap.current < DOUBLE_TAP_MS) {
        lastTap.current = 0;
        setZoom(NO_ZOOM);
      } else {
        lastTap.current = now;
      }
      return;
    }
    lastTap.current = 0;
    const box = e.currentTarget.getBoundingClientRect();
    const zone = tapZone(e.clientX - box.left, box.width, rtl);
    if (zone !== 'menu') {
      go(zone === 'forward' ? 1 : -1);
      return;
    }
    if (atEnd) {
      toggle();
      return;
    }
    // Still waiting on the last tap in the middle: this is its second tap.
    if (menuTimer.current) {
      clearTimeout(menuTimer.current);
      menuTimer.current = null;
      zoomTo(() => 2, e.clientX, e.clientY);
      return;
    }
    clearTimeout(menuTimer.current);
    menuTimer.current = setTimeout(() => {
      menuTimer.current = null;
      toggle();
    }, MENU_WAIT_MS);
  };

  const zoomed = zoom.scale > 1;
  const background = (THEMES[settings.theme] || THEMES.dark).bg;
  const moving = slide.x || slide.ms
    ? { transition: slide.ms ? `transform ${slide.ms}ms cubic-bezier(0.2, 0.8, 0.2, 1)` : 'none' }
    : {};
  // The spreads either side, drawn just off the screen so a pull shows them
  // and a turn needs no loading. Back is on the left, unless right to left.
  const before = canBack ? spreads[index - 1] : null;
  const after = !atEnd && index + 1 < spreads.length ? spreads[index + 1] : null;
  const neighbour = (spread, side) => spread && (
    <div key={`n${spread[0]}`} aria-hidden="true" data-testid={side < 0 ? 'comic-left' : 'comic-right'}
      className={`pointer-events-none absolute inset-0 flex justify-center ${NO_HOLD} ${bars ? 'items-start' : 'items-center'}`}
      style={{ transform: `translateX(calc(${side * 100}% + ${slide.x}px))`, ...moving }}>
      {(rtl ? [...spread].reverse() : spread).map((p) => (
        <img key={p} src={pageUrl(id, p)} alt=""
          className={`${fitClass(settings.comic_fit, bars, spread.length > 1)} ${spread.length > 1 ? '' : 'rounded-xs'}`}
          draggable={false} onLoad={(e) => noteWide(p, e.currentTarget)} />
      ))}
    </div>
  );
  // The comic's name is the page's heading (and the tab's title), for screen readers.
  const heading = <h1 className="sr-only">{chapter ? [chapter.series_name, chapter.title].filter(Boolean).join(' – ') : t('Comics')}</h1>;
  if (error) return <>{heading}<Problem error={error} /></>;
  // Pages wait for the person's own reader settings too: the defaults could
  // show two pages where they chose one, and a turn would skip a page.
  if (!chapter || !looks.loaded) return <>{heading}<Loading shape="comics" count={1} label={t('Loading the comic')} /></>;

  return (
    <div className="space-y-2">
      {heading}
      {bars && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <Link to={`/comics/series/${chapter.series_link || chapter.series_id}`} className="text-sky-400 hover:underline">
            ← {chapter.series_name}
          </Link>
          <span className="text-zinc-300">{chapter.title}{chapter.date ? ` · ${issueDate(chapter.date)}` : ''}</span>
          <span className="ml-auto text-zinc-400" aria-live="polite">
            {shown.length > 1
              ? t('Pages {from}–{to} of {total}', { from: shown[0] + 1, to: shown[1] + 1, total: chapter.pages })
              : t('Page {n} of {total}', { n: shown[0] + 1, total: chapter.pages })}
          </span>
          <button type="button" aria-label={t('Full screen')} title={t('Full screen')} onClick={() => setBars(false)}
            className="inline-flex h-11 min-w-11 items-center justify-center rounded-md text-zinc-200 hover:bg-zinc-800">
            <FullScreenIcon size={22} />
          </button>
          <LooksButton looks={looks} kind="comic" onFullScreen={() => setBars(false)} series={series} />
          {orderProblem && <p role="alert" className="w-full text-sm text-red-400">{orderProblem}</p>}
        </div>
      )}
      {/* The theme colours the space around the page; Warmth and Dim lie over
          it all. The art itself keeps its colours. */}
      <div className={bars ? 'relative' : 'reader-full'} style={{ background }}>
        <div ref={frame} data-testid="comic-frame" className={`relative overflow-hidden ${bars ? '' : 'h-full'}`}>
        <div ref={area}
          className={`relative flex cursor-pointer select-none justify-center rounded-sm ${NO_HOLD} ${zoomed ? 'overflow-hidden' : 'overflow-auto'} ${bars ? 'min-h-[50vh] items-start' : 'h-full items-center'}`}
          data-testid="comic-page" onClick={onClick} onPointerDown={onPointerDown} onPointerMove={onPointerMove}
          onPointerUp={onPointerEnd} onPointerCancel={onPointerEnd}
          onTransitionEnd={(e) => {
            if (e.target === e.currentTarget) finishTurn();
          }}
          style={{
            background,
            // Sideways moves and pinches come to the reader, rather than
            // scrolling or zooming the site. Up and down still scroll, while
            // there's more above or below (the bars, a page fitted to the
            // width); full screen or zoomed in, every move is the reader's.
            touchAction: !zoomed && (bars || settings.comic_fit === 'width') ? 'pan-y' : 'none',
            transform: slide.x ? `translateX(${slide.x}px)` : undefined,
            ...moving,
          }}
          title={t('Swipe or tap the sides to turn the page, tap the middle to show or hide the bars. Pinch or double-tap the middle to zoom.')}>
          {atEnd ? (
            <div className="card my-10 space-y-3 text-center">
              <p className="font-medium">{t('You finished {title}.', { title: chapter.title })}</p>
              <div className="flex flex-wrap justify-center gap-2">
                {chapter.next_id && (
                  <button type="button" className="btn"
                    onClick={(e) => { e.stopPropagation(); navigate(`/comics/read/${chapter.next_id}`); }}>
                    {t('Next issue')}
                  </button>
                )}
                <Link className="btn-quiet" to={`/comics/series/${chapter.series_link || chapter.series_id}`} onClick={(e) => e.stopPropagation()}>
                  {t('Back to the series')}
                </Link>
              </div>
            </div>
          ) : (
            <div ref={zoomBox} data-testid="comic-zoom" className="flex w-full shrink-0 items-start justify-center-safe"
              style={zoomed ? { transform: `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})`, transformOrigin: '0 0' } : undefined}>
              {(rtl ? [...shown].reverse() : shown).map((p) => (
                <img key={p} src={pageUrl(id, p)} alt={t('Page {n}', { n: p + 1 })} decoding="sync"
                  className={`${fitClass(settings.comic_fit, bars, shown.length > 1)} ${NO_HOLD} ${shown.length > 1 ? '' : 'rounded-xs'}`}
                  draggable={false} onLoad={(e) => noteWide(p, e.currentTarget)} />
              ))}
            </div>
          )}
        </div>
        {neighbour(before, rtl ? 1 : -1)}
        {neighbour(after, rtl ? -1 : 1)}
        </div>
        <Tint warmth={settings.warmth} dim={settings.dim} />
        {zoomed && (
          <button type="button" className="btn absolute bottom-3 left-3 z-20 shadow-lg" onClick={() => setZoom(NO_ZOOM)}>
            {t('Zoom out')}
          </button>
        )}
        {!bars && <FullScreenHelp hint={hint} onLeave={() => setBars(true)} />}
      </div>
      {bars && (
        <div className="flex items-center gap-3" dir={rtl ? 'rtl' : 'ltr'}>
          <input type="range" className="h-11 min-w-0 flex-1 accent-sky-500" aria-label={t('Page')} min={0}
            max={Math.max(chapter.pages - 1, 0)} value={page}
            onChange={(e) => {
              const v = Number(e.target.value);
              setAtEnd(false);
              turnTo((spreads[spreadIndexOf(spreads, v)] || [v])[0]);
            }} />
          {chapter.previous_id && (
            <Link className="btn-quiet shrink-0" to={`/comics/read/${chapter.previous_id}`} aria-label={t('Previous issue')}>
              <span aria-hidden="true" className="inline-flex items-center gap-1"><LeftIcon size={18} /><span className="hidden sm:inline">{t('Previous issue')}</span><span className="sm:hidden">{t('Prev')}</span></span>
            </Link>
          )}
          {chapter.next_id && (
            <Link className="btn-quiet shrink-0" to={`/comics/read/${chapter.next_id}`} aria-label={t('Next issue')}>
              <span aria-hidden="true" className="inline-flex items-center gap-1"><span className="hidden sm:inline">{t('Next issue')}</span><span className="sm:hidden">{t('Next')}</span><RightIcon size={18} /></span>
            </Link>
          )}
        </div>
      )}
    </div>
  );
}
