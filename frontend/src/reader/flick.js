// Turning a comic's pages with a finger: the rules, without the page.
// ComicReader.jsx feeds them what the finger did.
//
// A drag that goes sideways moves the page with the finger. On release it
// turns when it was a flick (fast, even if short) or went far enough, and
// slides back otherwise. A flick thrown back the way it came doesn't turn.
// Zoomed in, or on a page wider than the screen, a drag moves about the
// page; it turns only when it starts at the edge it pulls past, so moving
// about never turns by surprise.

export const MOVE_PX = 8; // a press that moves less than this is still a tap
export const FLICK_SPEED = 0.3; // px per ms (300 px a second): faster is a flick
export const FLICK_MIN_PX = 12; // a flick still has to travel this far
export const TURN_SHARE = 0.25; // a slow drag turns past a quarter of the page...
export const TURN_MOST_PX = 140; // ...or this far, whichever is less
export const SAMPLE_MS = 100; // speed is measured over the last 100 ms
export const PAST_END = 0.3; // the page gives this much where there's no page to turn to

// Where the finger has been, to tell its speed when it lets go. A finger that
// stopped before letting go has no speed.
export function makeTracker(windowMs = SAMPLE_MS) {
  let samples = [];
  return {
    add(x, y, t) {
      samples.push({ x, y, t });
      const cut = t - windowMs * 2;
      if (samples.length > 2 && samples[0].t < cut) samples = samples.filter((s) => s.t >= cut);
    },
    // { vx, vy } in px per ms, from the last windowMs.
    velocity() {
      if (samples.length < 2) return { vx: 0, vy: 0 };
      const last = samples[samples.length - 1];
      const first = samples.find((s) => s.t >= last.t - windowMs);
      if (!first || first === last) return { vx: 0, vy: 0 };
      const dt = Math.max(last.t - first.t, 1);
      return { vx: (last.x - first.x) / dt, vy: (last.y - first.y) / dt };
    },
  };
}

// Which way a drag goes once it's clearly moving: 'x', 'y', or null (still a tap).
export function dragAxis(dx, dy) {
  if (Math.abs(dx) < MOVE_PX && Math.abs(dy) < MOVE_PX) return null;
  return Math.abs(dx) >= Math.abs(dy) ? 'x' : 'y';
}

// How far a slow drag has to go to turn the page.
export const turnDistance = (width) => Math.min(TURN_MOST_PX, Math.max(MOVE_PX * 4, (width || 0) * TURN_SHARE));

// A finished sideways drag: 1 turns forward, -1 back, 0 slides back. dx is how
// far the finger went (left is negative), vx its speed at the end.
export function flickTurn({ dx, vx = 0, width, rtl = false }) {
  if (!dx) return 0;
  const fast = Math.abs(vx) >= FLICK_SPEED;
  if (fast && Math.sign(vx) !== Math.sign(dx)) return 0;
  const far = Math.abs(dx) >= turnDistance(width);
  if (!far && !(fast && Math.abs(dx) >= FLICK_MIN_PX)) return 0;
  // Pulling the page left brings in the next one, unless the book reads right to left.
  return (dx < 0) !== rtl ? 1 : -1;
}

// How far the page moves with the finger: all the way, or only a little where
// there's nothing to turn to (before the first page).
export function dragOffset(dx, { canBack = true, canForward = true, rtl = false } = {}) {
  const forward = (dx < 0) !== rtl;
  return (forward ? canForward : canBack) ? dx : dx * PAST_END;
}

// Zoomed in, or a page wider than the screen: whether a drag that moved about
// the page also turns it. atLeft and atRight: the page was at that edge when
// the drag began. Pulling left brings in what's to the right, so it turns only
// from the right edge.
export function edgeTurn({ dx, vx = 0, width, rtl = false, atLeft = false, atRight = false }) {
  const turn = flickTurn({ dx, vx, width, rtl });
  if (!turn) return 0;
  return (dx < 0 ? atRight : atLeft) ? turn : 0;
}

// The edges a zoomed page shows (see spreads.js clampZoom: x runs from 0 to
// width - width * scale).
export function zoomEdges(zoom, width) {
  return { atLeft: zoom.x >= -1, atRight: zoom.x <= width - width * zoom.scale + 1 };
}

// The edges a sideways-scrolling box shows.
export function scrollEdges({ scrollLeft, scrollWidth, clientWidth }) {
  return { atLeft: scrollLeft <= 1, atRight: scrollLeft >= scrollWidth - clientWidth - 1 };
}

// How long the page takes to slide the rest of the way: quicker after a fast flick.
export function slideMs(distance, speed = 0) {
  return Math.round(Math.min(260, Math.max(120, Math.abs(distance) / Math.max(Math.abs(speed), 1.2))));
}
