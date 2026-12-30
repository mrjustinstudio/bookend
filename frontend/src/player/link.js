// Keeps Bookend's windows in step: the pop-out player and any open tabs.
//
// - Only one window plays at a time: a window that starts playing says so,
//   and the others pause.
// - A window with a book loaded tells the others what's playing (and every
//   couple of seconds, so they notice when it's gone). A window with nothing
//   loaded shows that in its player bar, with buttons that send commands back.
// - "Pop out" opens a small window that plays the book from the same place;
//   this window stops. "Play here" asks that window to stop and hand the book
//   back.
//
// The windows talk over a BroadcastChannel, which only reaches pages of the
// same site in the same browser.

import { withBase } from '../base.js';
import { N, t } from '../i18n.js';

export const CHANNEL_NAME = 'bookend-player';
export const POPOUT_NAME = 'bookend-player';

// The pop-out's two shapes. The window opens at about this size, then fits
// itself to what's in it (see fitWindow.js), so it never needs a scrollbar.
export const POPOUT_LAYOUTS = {
  tall: { width: 360, height: 640 },
  wide: { width: 760, height: 256 },
};
const LAYOUT_KEY = 'bookend.popoutLayout';

export function popoutFeatures(layout = 'tall') {
  const { width, height } = POPOUT_LAYOUTS[layout] || POPOUT_LAYOUTS.tall;
  return `popup=yes,width=${width},height=${height}`;
}
export const POPOUT_FEATURES = popoutFeatures('tall');

function browserStorage() {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}

// The shape used last, so the player bar's Pop out button opens that one.
export function savedLayout(storage = browserStorage()) {
  try {
    return storage?.getItem(LAYOUT_KEY) === 'wide' ? 'wide' : 'tall';
  } catch {
    return 'tall';
  }
}

export function saveLayout(layout, storage = browserStorage()) {
  try {
    storage?.setItem(LAYOUT_KEY, layout === 'wide' ? 'wide' : 'tall');
  } catch {
    // Private windows can refuse; the choice just isn't remembered.
  }
}
export const HEARTBEAT_MS = 2000;
export const STALE_MS = 6000;
// Shown as t(POPUP_BLOCKED).
export const POPUP_BLOCKED = N('Your browser blocked the pop-out window. Allow pop-ups for Bookend, then try again.');

const ACTIONS = new Set(['toggle', 'rewind', 'forward', 'hand-back']);

export function whereLabel(remote) {
  if (remote.mini) return remote.playing ? t('Playing in the pop-out window') : t('Paused in the pop-out window');
  return remote.playing ? t('Playing in another Bookend window') : t('Paused in another Bookend window');
}

export function miniUrl(itemId, time, playing, layout = 'tall') {
  const q = new URLSearchParams({ item: itemId, t: String(Math.max(0, Math.floor(time))) });
  if (playing) q.set('play', '1');
  if (layout === 'wide') q.set('layout', 'wide');
  return `/mini?${q}`;
}

// The pop-out's own address once it has started: the book and the shape.
export function miniHome(itemId, layout = 'tall') {
  const q = new URLSearchParams({ item: itemId });
  if (layout === 'wide') q.set('layout', 'wide');
  return `/mini?${q}`;
}

export function readMiniQuery(search) {
  const q = new URLSearchParams(search);
  const t = Number(q.get('t'));
  return {
    item: q.get('item'),
    at: q.has('t') && Number.isFinite(t) && t >= 0 ? t : null,
    play: q.get('play') === '1',
    layout: q.get('layout') === 'wide' ? 'wide' : 'tall',
  };
}

export function openChannel() {
  return typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(CHANNEL_NAME);
}

function newId() {
  return typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `w${Math.random().toString(36).slice(2)}`;
}

const browserTimers = {
  setTimeout: (fn, ms) => setTimeout(fn, ms),
  clearTimeout: (id) => clearTimeout(id),
  setInterval: (fn, ms) => setInterval(fn, ms),
  clearInterval: (id) => clearInterval(id),
};

export class PlayerLink {
  constructor({ player, channel = null, mini = false, id = newId(), timers = browserTimers, closeWindow = () => window.close() }) {
    this.player = player;
    this.channel = channel;
    this.mini = mini;
    this.id = id;
    this.timers = timers;
    this.closeWindow = closeWindow;
    this.remote = null; // what another window is playing: { id, title, playing, ... }
    this.listeners = new Set();
    this.wasPlaying = false;
    this.hadSession = false;
    this.staleTimer = null;
    this.heartbeat = null;
    this.stopFns = [];
    this.started = false;
    this.subscribe = this.subscribe.bind(this);
    this.getRemote = this.getRemote.bind(this);
    this.onMessage = this.onMessage.bind(this);
  }

  // --- for the screens ---------------------------------------------------------

  subscribe(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  getRemote() {
    return this.remote;
  }

  setRemote(remote) {
    if (this.staleTimer !== null) this.timers.clearTimeout(this.staleTimer);
    this.staleTimer = remote ? this.timers.setTimeout(() => this.setRemote(null), STALE_MS) : null;
    this.remote = remote;
    this.listeners.forEach((listener) => listener());
  }

  // --- talking to the other windows -------------------------------------------

  start() {
    if (!this.channel || this.started) return;
    this.started = true;
    this.channel.addEventListener('message', this.onMessage);
    this.stopFns.push(() => this.channel.removeEventListener('message', this.onMessage));
    this.stopFns.push(this.player.subscribe(() => this.localChanged()));
    this.heartbeat = this.timers.setInterval(() => this.sendState(), HEARTBEAT_MS);
    this.stopFns.push(() => this.timers.clearInterval(this.heartbeat));
    this.localChanged();
  }

  stop() {
    this.leave();
    this.started = false;
    this.stopFns.splice(0).forEach((fn) => fn());
    if (this.staleTimer !== null) this.timers.clearTimeout(this.staleTimer);
    if (this.channel && this.channel.close) this.channel.close();
  }

  // The page is closing: the others stop showing it.
  leave() {
    if (this.hadSession) this.post({ type: 'gone' });
    this.hadSession = false;
  }

  post(message) {
    if (this.channel) this.channel.postMessage({ ...message, from: this.id });
  }

  summary() {
    const state = this.player.getState();
    const { session } = state;
    const chapter = session.chapters[this.player.chapterIndex()];
    return {
      item_id: session.item_id,
      title: session.title,
      author: session.author,
      cover: session.cover,
      duration: session.duration,
      chapter: chapter ? chapter.title : null,
      time: state.time,
      playing: state.playing,
      mini: this.mini,
    };
  }

  sendState() {
    if (this.player.getState().session) this.post({ type: 'state', state: this.summary() });
  }

  localChanged() {
    const { session, playing } = this.player.getState();
    if (playing && !this.wasPlaying) this.post({ type: 'playing' });
    this.wasPlaying = playing;
    if (session) {
      this.hadSession = true;
      this.sendState();
    } else {
      this.leave();
    }
  }

  onMessage(event) {
    const message = event && event.data;
    if (!message || typeof message !== 'object' || message.from === this.id) return;
    switch (message.type) {
      case 'playing':
        if (this.player.getState().playing) this.player.pause();
        break;
      case 'state':
        if (message.state && typeof message.state === 'object') this.setRemote({ ...message.state, id: message.from });
        break;
      case 'gone':
        if (this.remote && this.remote.id === message.from) this.setRemote(null);
        break;
      case 'command':
        if (message.to === this.id && ACTIONS.has(message.action)) this.run(message.action, message.from);
        break;
      case 'handed-back':
        if (message.to === this.id && typeof message.item_id === 'string') {
          this.setRemote(null);
          this.player.start(message.item_id, { at: Number(message.time) || 0, autoplay: Boolean(message.playing) });
        }
        break;
      default:
    }
  }

  run(action, from) {
    const player = this.player;
    if (action === 'toggle') player.toggle();
    else if (action === 'rewind') player.rewind();
    else if (action === 'forward') player.forward();
    else if (action === 'hand-back') this.handBack(from);
  }

  // Stop here and let window `to` carry on from the same place.
  async handBack(to) {
    const state = this.player.getState();
    if (!state.session || state.session.music) return;
    const message = {
      type: 'handed-back',
      to,
      item_id: state.session.item_id,
      time: this.player.currentTime(),
      playing: state.playing,
    };
    await this.player.closeSession();
    this.post(message);
    if (this.mini) this.closeWindow();
  }

  // Ask the window that's playing to do something.
  command(action) {
    if (this.remote && ACTIONS.has(action)) this.post({ type: 'command', to: this.remote.id, action });
  }

  // Open the small player window at this place and stop playing here. The
  // shape is the one used last unless one is given.
  popOut(openWindow = (url, name, features) => window.open(url, name, features), layout = savedLayout()) {
    const state = this.player.getState();
    // Music plays in this window only (the small window opens books).
    if (!state.session || state.session.music) return false;
    const url = withBase(miniUrl(state.session.item_id, this.player.currentTime(), state.playing, layout));
    const win = openWindow(url, POPOUT_NAME, popoutFeatures(layout));
    if (!win) {
      this.player.set({ note: t(POPUP_BLOCKED) });
      return false;
    }
    this.player.closeSession();
    return true;
  }
}
