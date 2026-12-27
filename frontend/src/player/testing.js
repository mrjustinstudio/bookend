// Stand-ins for the player's tests: an audio element, the server and
// timers. Used only by tests.
import { vi } from 'vitest';
import { PlayerEngine } from './engine.js';
import { PLAYER_DEFAULTS } from './settings.js';

// Stands in for the browser's <audio>: it plays whatever it's told, and
// tests send it the events a real one would.
export class FakeAudio extends EventTarget {
  constructor() {
    super();
    this.src = '';
    this.currentTime = 0;
    this.paused = true;
    this.playbackRate = 1;
    this.defaultPlaybackRate = 1;
    this.volume = 1;
    this.plays = 0;
  }

  canPlayType(type) {
    return ['audio/mpeg', 'audio/mp4'].includes(type) ? 'probably' : '';
  }

  play() {
    this.plays += 1;
    this.paused = false;
    this.emit('play');
    return Promise.resolve();
  }

  pause() {
    if (this.paused) return;
    this.paused = true;
    this.emit('pause');
  }

  emit(name) {
    this.dispatchEvent(new Event(name));
  }
}

// Armada in three files of 100 s, with three chapters. You stopped at 150 s.
export function armada(over = {}) {
  return {
    session_id: 'play-1',
    item_id: 'item-armada',
    title: 'Armada',
    author: 'Ernest Cline',
    cover: '/api/items/item-armada/cover?v=1',
    duration: 300,
    start_time: 150,
    converted: false,
    tracks: [0, 1, 2].map((n) => ({
      index: n + 1,
      start_offset: n * 100,
      duration: 100,
      mime_type: 'audio/mpeg',
      url: `/api/items/item-armada/audio/${100 + n}`,
    })),
    chapters: [
      { start: 0, end: 60, title: 'One' },
      { start: 60, end: 160, title: 'Two' },
      { start: 160, end: 300, title: 'Three' },
    ],
    ...over,
  };
}

function fakeServer(replies = {}) {
  const calls = [];
  let started = 0;
  const request = vi.fn(async (path, init = {}) => {
    const method = init.method || 'GET';
    calls.push({ path, method, body: init.body });
    const reply = replies[`${method} ${path}`];
    if (typeof reply === 'function') return reply(init);
    if (reply !== undefined) return reply;
    if (path.endsWith('/play')) {
      started += 1;
      return armada({ session_id: `play-${started}`, item_id: path.split('/')[2] });
    }
    if (path.endsWith('/save')) return { open: true };
    if (path.endsWith('/close')) return { closed: true };
    throw Object.assign(new Error(`no reply for ${method} ${path}`), { status: 500 });
  });
  return { request, calls };
}

// Timers that wait for the test: the one-second tick never runs (tests call
// tick() themselves), and delayed jobs run when the test says runAll().
export function manualTimers() {
  const waiting = new Map();
  let next = 0;
  return {
    setInterval: () => 0,
    clearInterval: () => {},
    setTimeout: (fn) => {
      next += 1;
      waiting.set(next, fn);
      return next;
    },
    clearTimeout: (id) => waiting.delete(id),
    runAll() {
      const jobs = [...waiting.values()];
      waiting.clear();
      jobs.forEach((job) => job());
    },
  };
}

export function makeEngine(opts = {}) {
  const audio = new FakeAudio();
  const server = fakeServer(opts.replies);
  let clock = 1_000_000;
  const leaveRequest = vi.fn();
  const timers = manualTimers();
  const engine = new PlayerEngine({
    audio,
    request: server.request,
    timers,
    mediaSession: opts.mediaSession || null,
    MediaMetadata: opts.MediaMetadata,
    leaveRequest,
    now: () => clock,
    settings: { ...PLAYER_DEFAULTS, ...opts.settings },
  });
  const advance = (ms) => {
    clock += ms;
  };
  return { engine, audio, server, advance, leaveRequest, timers };
}
