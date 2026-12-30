// Lists the words each website translation file (frontend/src/locales/*.json)
// is missing or no longer needs. With --write LANG, adds LANG's missing words
// (empty, so they stay English until filled in) and drops ones the code
// doesn't use. With --list, prints every word the code uses, one per line.
//   node scripts/i18n-check.mjs
//   node scripts/i18n-check.mjs --write es
import { readFileSync, readdirSync, statSync, writeFileSync, existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { keysIn } from './i18n-keys.mjs';

const src = join(dirname(fileURLToPath(import.meta.url)), '..', 'src');
const locales = join(src, 'locales');

function sources(folder) {
  return readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    if (statSync(path).isDirectory()) return name === 'locales' ? [] : sources(path);
    return /\.(jsx?)$/.test(name) && !/\.test\./.test(name) && name !== 'i18n.js' ? [readFileSync(path, 'utf8')] : [];
  });
}

export function usedKeys() {
  return [...new Set(sources(src).flatMap(keysIn))].sort();
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const used = usedKeys();
  if (process.argv.includes('--list')) {
    for (const key of used) console.log(key);
    process.exit(0);
  }
  const write = process.argv.indexOf('--write');
  const only = write >= 0 ? process.argv[write + 1] : null;
  const files = readdirSync(locales).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5));
  if (only && !files.includes(only)) files.push(only);
  console.log(`${used.length} words in the website's code.`);
  for (const lang of files.sort()) {
    const path = join(locales, `${lang}.json`);
    const words = existsSync(path) ? JSON.parse(readFileSync(path, 'utf8')) : {};
    const missing = used.filter((k) => !words[k] || (typeof words[k] === 'object' && !words[k].other));
    const stale = Object.keys(words).filter((k) => !used.includes(k));
    console.log(`${lang}: ${missing.length} missing, ${stale.length} no longer used`);
    if (lang === only) {
      const out = {};
      for (const k of used) out[k] = words[k] ?? (k.includes('|') ? { one: '', other: '' } : '');
      writeFileSync(path, `${JSON.stringify(out, null, 2)}\n`);
      console.log(`Wrote ${path}`);
    }
  }
}
