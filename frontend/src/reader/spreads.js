import { useEffect, useState } from 'react';

// Two pages side by side, like an open comic. The cover shows alone, and so
// does a wide page (one that's already both halves of a spread); the rest go
// in pairs. Each spread is a list of page indexes, lowest first.
export function spreadsFor(pages, wide = new Set(), two = true) {
  const out = [];
  if (!two) {
    for (let p = 0; p < pages; p += 1) out.push([p]);
    return out;
  }
  let p = 0;
  if (pages > 0) {
    out.push([0]);
    p = 1;
  }
  while (p < pages) {
    if (wide.has(p) || p + 1 >= pages || wide.has(p + 1)) {
      out.push([p]);
      p += 1;
    } else {
      out.push([p, p + 1]);
      p += 2;
    }
  }
  return out;
}

export function spreadIndexOf(spreads, page) {
  const i = spreads.findIndex((s) => s.includes(page));
  return i < 0 ? 0 : i;
}

// "auto": two pages when the window is wider than it is tall and has room
// (a computer, a tablet or a phone on its side); one when it's upright.
export function showTwo(setting, width, height) {
  if (setting === 'double') return true;
  if (setting === 'single') return false;
  return width > height && width >= 640;
}

// A page is wide when it's clearly wider than it is tall.
export const isWide = (img) => Boolean(img && img.naturalWidth && img.naturalWidth > img.naturalHeight * 1.1);

export function useWindowSize() {
  const read = () => ({ width: window.innerWidth, height: window.innerHeight });
  const [size, setSize] = useState(read);
  useEffect(() => {
    const onResize = () => setSize(read());
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);
  return size;
}

// Zoom: how big, and how far the page has moved (pixels, from its top left).
export const NO_ZOOM = { scale: 1, x: 0, y: 0 };
export const MOST_ZOOM = 4;

// Keep a zoomed page covering its box: never pulled in from an edge further
// than its own size allows.
export function clampZoom({ scale, x, y }, width, height) {
  const s = Math.min(MOST_ZOOM, Math.max(1, scale));
  if (s <= 1.01) return NO_ZOOM;
  return {
    scale: s,
    x: Math.min(0, Math.max(width - width * s, x)),
    y: Math.min(0, Math.max(height - height * s, y)),
  };
}

// Zoom to `scale` around a point (pixels from the box's top left), so what's
// under that point stays there.
export function zoomAt(zoom, scale, px, py, width, height) {
  const cx = (px - zoom.x) / zoom.scale;
  const cy = (py - zoom.y) / zoom.scale;
  return clampZoom({ scale, x: px - cx * scale, y: py - cy * scale }, width, height);
}
