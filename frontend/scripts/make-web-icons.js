// Writes the website's icons into public/, dark and light: the tab's small
// icon (favicon.svg draws itself; this is the PNG for browsers without SVG),
// the iPhone home-screen icon and the installed app's icons.
//   node scripts/make-web-icons.js
// index.html picks the tab icon by the browser's light or dark setting;
// public/look.js picks the home-screen and app icons by the look in use.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { LOOKS, icon } from './bookend-icon.js';

const PUBLIC = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'public');

// The installed app's "maskable" icon keeps the mark inside the middle 72%,
// which every launcher shape leaves alone. The iPhone's covers 82%.
const SAFE = 64 / 0.72;
const IPHONE = 78;

// [file, size, options, opaque]
export function plan() {
  const files = [];
  for (const [suffix, look] of [
    ['', LOOKS['sky-dark']],
    ['-light', LOOKS['sky-light']],
  ]) {
    files.push([`favicon${suffix}-32.png`, 32, { look }, false]);
    files.push([`apple-touch-icon${suffix}.png`, 180, { look, span: IPHONE, square: true }, true]);
    files.push([`icon${suffix}-192.png`, 192, { look }, false]);
    files.push([`icon${suffix}-512.png`, 512, { look }, false]);
    files.push([`icon-maskable${suffix}-512.png`, 512, { look, span: SAFE, square: true }, true]);
  }
  return files;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  for (const [name, size, options, opaque] of plan()) {
    fs.writeFileSync(path.join(PUBLIC, name), icon(size, options, opaque));
    console.log('wrote', name);
  }
}
