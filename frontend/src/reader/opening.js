// Opening a book takes a few steps (the reader, the book's file, the book,
// the saved place). Each gets a time limit, and errors foliate-js reports
// only to the browser end the wait too, so a book that won't open ends in a
// message instead of "Opening the book…" for good.

import { t } from '../i18n.js';

export const LIMITS = {
  details: 30000, // the book's details and saved place, from Bookend
  reader: 30000, // foliate-js's own files
  file: 120000, // the book's file
  open: 60000, // foliate-js reading the file
  place: 20000, // going to the saved place
  start: 30000, // going to the start instead
};

export class OpenError extends Error {}

export function withLimit(promise, ms, message) {
  let timer;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new OpenError(message)), ms);
  });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}

const fromReader = (where) => typeof where === 'string' && where.includes('/foliate/');

// An error thrown inside foliate-js's "page loaded" handler never reaches the
// promise that waits for the page, so that wait would never end. The browser
// still reports the error: listen for those from foliate-js while a book opens.
export function watchReaderErrors(target = window) {
  let fail = () => {};
  const failed = new Promise((_, reject) => {
    fail = reject;
  });
  failed.catch(() => {});
  const onError = (e) => {
    const err = e.error;
    if (fromReader(e.filename) || fromReader(err && err.stack)) fail(new OpenError(describe(err || e.message)));
  };
  const onRejection = (e) => {
    const err = e.reason;
    if (fromReader(err && err.stack)) fail(new OpenError(describe(err)));
  };
  target.addEventListener('error', onError);
  target.addEventListener('unhandledrejection', onRejection);
  return {
    failed,
    stop() {
      target.removeEventListener('error', onError);
      target.removeEventListener('unhandledrejection', onRejection);
    },
  };
}

function describe(err) {
  if (!err) return t('unknown error');
  if (typeof err === 'string') return err;
  return [err.name, err.message].filter(Boolean).join(': ') || String(err);
}

// The words shown when a book doesn't open: which step (already translated,
// like "reading the file"), and what went wrong.
export function openProblem(step, err) {
  const detail = err instanceof OpenError ? err.message : describe(err);
  return t('This book didn’t open ({step}): {detail}', { step, detail });
}

export function sizeInWords(bytes) {
  if (!bytes || bytes <= 0) return '';
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? t('{n} MB', { n: mb.toFixed(1) }) : t('{n} KB', { n: Math.max(1, Math.round(bytes / 1024)) });
}
