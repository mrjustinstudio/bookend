// Draws Bookend's mark (an open book: lines of text on the left page, a play
// button on the right) into PNG files, with nothing to install. The shapes are
// public/favicon.svg's, on its 64-unit square. make-web-icons.js writes the
// website's icons with it; the phone app's icon script uses it too.
import zlib from 'node:zlib';

// Looks: the tile behind the mark, the book, and the cut-outs (the lines and
// the play button, which show the tile's colour through the pages).
export const LOOKS = {
  'sky-dark': { tile: '#09090b', book: '#38bdf8' },
  'sky-light': { tile: '#f0f9ff', book: '#0284c7' },
  'amber-dark': { tile: '#1c1917', book: '#fbbf24' },
  'amber-light': { tile: '#fffbeb', book: '#b45309' },
};

const hex = (h) => [1, 3, 5].map((i) => Number.parseInt(h.slice(i, i + 2), 16));

// A cubic curve as straight pieces, close enough at any icon size.
function curve(points, [x0, y0], [x1, y1], [x2, y2], [x3, y3], pieces = 48) {
  for (let i = 1; i <= pieces; i++) {
    const t = i / pieces;
    const u = 1 - t;
    points.push([
      u * u * u * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3,
      u * u * u * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y3,
    ]);
  }
  return points;
}

// favicon.svg: M30 19C24 15 16 14 9 16V47C16 45 24 46 30 50Z, and its mirror.
function page(flip) {
  const f = ([x, y]) => [flip ? 64 - x : x, y];
  const pts = [f([30, 19])];
  curve(pts, f([30, 19]), f([24, 15]), f([16, 14]), f([9, 16]));
  pts.push(f([9, 47]));
  curve(pts, f([9, 47]), f([16, 45]), f([24, 46]), f([30, 50]));
  return pts;
}

const LEFT = page(false);
const RIGHT = page(true);
const PLAY = [
  [39.5, 26],
  [39.5, 40],
  [50.5, 33],
];
// Lines 2.4 wide with round ends: [x from, x to, y].
const LINES = [
  [14, 25, 25.5],
  [14, 25, 31.5],
  [14, 22, 37.5],
];
const LINE_R = 1.2;
const TILE_R = 14;

// Where a straight-edged shape crosses the line at height y: the x ranges inside it.
function polygonSpans(pts, y, out) {
  const xs = [];
  for (let i = 0; i < pts.length; i++) {
    const [ax, ay] = pts[i];
    const [bx, by] = pts[(i + 1) % pts.length];
    if (ay <= y === by <= y) continue;
    xs.push(ax + ((y - ay) / (by - ay)) * (bx - ax));
  }
  xs.sort((a, b) => a - b);
  for (let i = 0; i + 1 < xs.length; i += 2) out.push([xs[i], xs[i + 1]]);
  return out;
}

function lineSpans(y, out) {
  for (const [x0, x1, ly] of LINES) {
    const dy = Math.abs(y - ly);
    if (dy > LINE_R) continue;
    const dx = Math.sqrt(LINE_R * LINE_R - dy * dy);
    out.push([x0 - dx, x1 + dx]);
  }
  return out;
}

// The 64-unit tile with rounded corners, or (`square`) without.
function tileSpans(y, square) {
  if (y < 0 || y > 64) return [];
  if (square) return [[0, 64]];
  const r = TILE_R;
  const dy = y < r ? r - y : y > 64 - r ? y - (64 - r) : 0;
  const dx = r - Math.sqrt(Math.max(0, r * r - dy * dy));
  return [[dx, 64 - dx]];
}

const inside = (spans, x) => spans.some(([a, b]) => x >= a && x <= b);

// Pixels (RGBA) of a `size` square. Options:
//   look: { tile, book } colours (#rrggbb); tile null leaves it see-through,
//     and `cut` (default: the tile's colour) colours the lines and play button.
//   span: how many of the mark's 64 units the picture covers (64: the whole
//     favicon tile; bigger shrinks the mark, for app icons' safe areas).
//   square: a full square tile, no rounded corners (phone icons).
//   round: see-through outside a circle (old Android round icons).
export function draw(size, { look, span = 64, square = false, round = false }) {
  const tile = look.tile ? hex(look.tile) : null;
  const book = hex(look.book);
  const cut = look.cut === null ? null : hex(look.cut || look.tile);
  const px = Buffer.alloc(size * size * 4);
  const n = 4; // 4x4 samples a pixel, so the edges are smooth
  const unit = span / size;
  const offset = 32 - span / 2;
  for (let y = 0; y < size; y++) {
    const rows = [];
    for (let sy = 0; sy < n; sy++) {
      const v = offset + (y + (sy + 0.5) / n) * unit;
      const bookSpans = polygonSpans(RIGHT, v, polygonSpans(LEFT, v, []));
      const cutSpans = lineSpans(v, polygonSpans(PLAY, v, []));
      // With the tile drawn full-bleed (span > 64), the background fills the square.
      rows.push({ v, bookSpans, cutSpans, tileSpans: span > 64 ? [[-1e9, 1e9]] : tileSpans(v, square) });
    }
    for (let x = 0; x < size; x++) {
      let r = 0;
      let g = 0;
      let b = 0;
      let a = 0;
      for (const row of rows) {
        for (let sx = 0; sx < n; sx++) {
          const u = offset + (x + (sx + 0.5) / n) * unit;
          if (round) {
            const du = (u - 32) / span;
            const dv = (row.v - 32) / span;
            if (du * du + dv * dv > 0.25) continue;
          }
          let c = null;
          if (inside(row.bookSpans, u)) c = inside(row.cutSpans, u) ? cut : book;
          else if (tile && inside(row.tileSpans, u)) c = tile;
          if (!c) continue;
          r += c[0];
          g += c[1];
          b += c[2];
          a += 1;
        }
      }
      const i = (y * size + x) * 4;
      // Colours averaged over the covered samples only; see-through by how many weren't.
      const cover = a || 1;
      px[i] = Math.round(r / cover);
      px[i + 1] = Math.round(g / cover);
      px[i + 2] = Math.round(b / cover);
      px[i + 3] = Math.round((a / (n * n)) * 255);
    }
  }
  return px;
}

function crc32(buf) {
  let c = ~0;
  for (let i = 0; i < buf.length; i++) {
    c ^= buf[i];
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
  }
  return ~c >>> 0;
}

function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([len, body, crc]);
}

// A PNG file: RGBA, or RGB when `opaque` (the App Store refuses icons with alpha).
export function png(size, px, opaque = false) {
  const ch = opaque ? 3 : 4;
  const raw = Buffer.alloc(size * (size * ch + 1));
  for (let y = 0; y < size; y++) {
    raw[y * (size * ch + 1)] = 0;
    for (let x = 0; x < size; x++) {
      const s = (y * size + x) * 4;
      const d = y * (size * ch + 1) + 1 + x * ch;
      raw[d] = px[s];
      raw[d + 1] = px[s + 1];
      raw[d + 2] = px[s + 2];
      if (!opaque) raw[d + 3] = px[s + 3];
    }
  }
  const head = Buffer.alloc(13);
  head.writeUInt32BE(size, 0);
  head.writeUInt32BE(size, 4);
  head[8] = 8;
  head[9] = opaque ? 2 : 6;
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', head),
    chunk('IDAT', zlib.deflateSync(raw, { level: 9 })),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

export function icon(size, options, opaque = false) {
  return png(size, draw(size, options), opaque);
}
