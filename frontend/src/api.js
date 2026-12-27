// Small wrapper around fetch for Bookend's own API. Errors carry the
// server's plain-language message so pages can show it as is.

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// How long a request may take, body included, before the page stops waiting and says so
// (a lost connection otherwise leaves it "Loading…" for good). The server's own calls to
// Audiobookshelf stop after 20 seconds, so a minute leaves room for the slow admin pages;
// uploads get two. A caller with a known slow job passes its own `timeout`.
export const TIMEOUT_MS = 60_000;
export const UPLOAD_TIMEOUT_MS = 120_000;
export const TIMED_OUT = "Bookend didn't answer in time. Check your connection, then try again.";

// `file` sends a picture or other file as the body, as it is (uploads).
export async function api(path, { method = 'GET', body, file, timeout } = {}) {
  const controller = new AbortController();
  const limit = timeout ?? (file !== undefined ? UPLOAD_TIMEOUT_MS : TIMEOUT_MS);
  const timer = setTimeout(() => controller.abort(), limit);
  const init = { method, credentials: 'same-origin', headers: {}, signal: controller.signal };
  if (file !== undefined) {
    init.headers['Content-Type'] = file.type || 'application/octet-stream';
    init.body = file;
  } else if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  try {
    const res = await fetch(`/api${path}`, init);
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
      else if (Array.isArray(detail)) message = 'Please check what you typed.';
      else message = `Something went wrong (${res.status}).`;
      throw new ApiError(res.status, message);
    }
    return data;
  } catch (err) {
    if (controller.signal.aborted && !(err instanceof ApiError)) throw new ApiError(0, TIMED_OUT);
    throw err;
  } finally {
    clearTimeout(timer);
  }
}
