// Small wrapper around fetch for Bookend's own API. Errors carry the
// server's plain-language message so pages can show it as is.

import { withBase } from './base.js';
import { N, currentLanguage, t } from './i18n.js';

export class ApiError extends Error {
  constructor(status, message, path = '', code = null) {
    super(message);
    this.status = status;
    this.path = path;
    // What went wrong, in a word that doesn't change with the language
    // (the server's X-Bookend-Problem header), such as 'kindle-address'.
    this.code = code;
  }
}

// When Bookend itself can't be reached (no answer at all, or none in time),
// the page says so in a banner and keeps what it showed (components/States.jsx
// ConnectionBanner). Any answer from Bookend, even an error, means it's back.
export const OFFLINE = 'bookend:offline';
export const ONLINE = 'bookend:online';
const tell = (name) => window.dispatchEvent(new Event(name));

// How long a request may take, body included, before the page stops waiting and says so
// (a lost connection otherwise leaves it "Loading…" for good). The server's own calls to
// Audiobookshelf stop after 20 seconds, so a minute leaves room for the slow admin pages;
// uploads get two. A caller with a known slow job passes its own `timeout`.
export const TIMEOUT_MS = 60_000;
export const UPLOAD_TIMEOUT_MS = 120_000;
export const TIMED_OUT = N("Bookend didn't answer in time. Check your connection, then try again.");
export const CANT_REACH = N("Can't reach Bookend. Check your connection, then try again.");

// `file` sends a picture or other file as the body, as it is (uploads).
export async function api(path, { method = 'GET', body, file, timeout } = {}) {
  const controller = new AbortController();
  const limit = timeout ?? (file !== undefined ? UPLOAD_TIMEOUT_MS : TIMEOUT_MS);
  const timer = setTimeout(() => controller.abort(), limit);
  // The server's own words come back in the language the page is in.
  const init = { method, credentials: 'same-origin', headers: { 'Accept-Language': currentLanguage() }, signal: controller.signal };
  if (file !== undefined) {
    init.headers['Content-Type'] = file.type || 'application/octet-stream';
    init.body = file;
  } else if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  try {
    let res;
    try {
      res = await fetch(withBase(`/api${path}`), init);
    } catch (err) {
      if (!controller.signal.aborted) tell(OFFLINE);
      throw err;
    }
    tell(ONLINE);
    if (res.status === 204) return null;
    let data;
    try {
      data = await res.json();
    } catch (err) {
      if (controller.signal.aborted) throw err;
      data = null;
    }
    if (!res.ok) {
      const detail = data && data.detail;
      let message;
      if (typeof detail === 'string') message = detail;
      else if (Array.isArray(detail)) message = t('Please check what you typed.');
      else message = t('Something went wrong ({status}).', { status: res.status });
      const code = (res.headers && typeof res.headers.get === 'function' && res.headers.get('X-Bookend-Problem')) || null;
      throw new ApiError(res.status, message, path, code);
    }
    return data;
  } catch (err) {
    if (controller.signal.aborted && !(err instanceof ApiError)) {
      tell(OFFLINE);
      throw new ApiError(0, t(TIMED_OUT), path);
    }
    if (err instanceof TypeError) throw new ApiError(0, t(CANT_REACH), path);
    throw err;
  } finally {
    clearTimeout(timer);
  }
}
