import { afterEach, expect, it, vi } from 'vitest';
import { ApiError, CANT_REACH, OFFLINE, ONLINE, TIMED_OUT, api } from './api.js';

// A fetch that never answers until the page gives up on it.
function never(init) {
  return new Promise((_, reject) => {
    init.signal.addEventListener('abort', () => reject(new DOMException('The user aborted a request.', 'AbortError')));
  });
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('stops waiting after a minute and says so', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn((url, init) => never(init)));
  const answer = api('/library');
  const check = expect(answer).rejects.toMatchObject({ status: 0, message: TIMED_OUT });
  await vi.advanceTimersByTimeAsync(59_000);
  await vi.advanceTimersByTimeAsync(1_000);
  await check;
});

it('waits for the whole answer, not just its first bytes', async () => {
  vi.useFakeTimers();
  const res = { ok: true, status: 200, json: () => never(init) };
  let init;
  vi.stubGlobal('fetch', vi.fn((url, i) => { init = i; return Promise.resolve(res); }));
  const answer = api('/library');
  const check = expect(answer).rejects.toBeInstanceOf(ApiError);
  await vi.advanceTimersByTimeAsync(60_000);
  await check;
  await expect(answer).rejects.toMatchObject({ message: TIMED_OUT });
});

it('gives uploads two minutes, and a caller its own limit', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn((url, init) => never(init)));
  let settled = false;
  const upload = api('/pictures', { method: 'POST', file: new Blob(['x'], { type: 'image/png' }) });
  upload.catch(() => { settled = true; });
  await vi.advanceTimersByTimeAsync(90_000);
  expect(settled).toBe(false);
  await vi.advanceTimersByTimeAsync(30_000);
  await expect(upload).rejects.toMatchObject({ message: TIMED_OUT });

  const quick = api('/library', { timeout: 5_000 });
  const check = expect(quick).rejects.toMatchObject({ message: TIMED_OUT });
  await vi.advanceTimersByTimeAsync(5_000);
  await check;
});

it("an answer in time is unchanged, and the server's message still shows", async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 403, json: async () => ({ detail: 'Admins only.' }) })));
  await expect(api('/admin/users')).rejects.toMatchObject({ status: 403, message: 'Admins only.' });
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ ok: true }) })));
  await expect(api('/system/health')).resolves.toEqual({ ok: true });
});

it("says Bookend can't be reached, never a raw \"Failed to fetch\", and tells the page", async () => {
  const heard = [];
  const off = () => heard.push('offline');
  const on = () => heard.push('online');
  window.addEventListener(OFFLINE, off);
  window.addEventListener(ONLINE, on);
  vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
  await expect(api('/home')).rejects.toMatchObject({ status: 0, message: CANT_REACH, path: '/home' });
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 502, json: async () => ({ detail: 'Nope.' }) })));
  await expect(api('/home')).rejects.toMatchObject({ status: 502 });
  window.removeEventListener(OFFLINE, off);
  window.removeEventListener(ONLINE, on);
  // Any answer from Bookend, even an error, means it's back.
  expect(heard).toEqual(['offline', 'online']);
});
