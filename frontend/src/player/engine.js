// The player: one audio element playing a book as one timeline, with a
// listening session in Audiobookshelf (through Bookend) that keeps your
// place on every device.
//
// It lives outside React so it keeps playing while you move between pages;
// PlayerContext.jsx connects it to the screens. Everything it talks to
// (the audio element, the server, timers, the lock screen) is passed in,
// so tests can stand in for each one.

import { api } from '../api.js';
import { formatClock } from '../format.js';
import { fromServer, PLAYER_DEFAULTS } from './settings.js';
import {
  canPlayHls,
  chapterIndexAt,
  clamp,
  nextChapterTarget,
  playableTypes,
  previousChapterTarget,
  roundSpeed,
  sleepVolume,
  stepSpeed,
  trackAt,
} from './timeline.js';

// A moment of silence. Phones only let sound start from a tap, and the
// book's address is only known after asking the server, so the tap first
// plays this to claim the speaker.
export const SILENCE = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
// After a pause this long, pressing play checks whether another device
// moved your place on meanwhile.
export const CHECK_ELSEWHERE_AFTER_SECONDS = 20;

const browserTimers = {
  setInterval: (fn, ms) => setInterval(fn, ms),
  clearInterval: (id) => clearInterval(id),
  setTimeout: (fn, ms) => setTimeout(fn, ms),
  clearTimeout: (id) => clearTimeout(id),
};

function browserMediaSession() {
  return typeof navigator !== 'undefined' && navigator.mediaSession ? navigator.mediaSession : null;
}

// Sends the last place while the page is closing.
function sendWhileLeaving(path, body) {
  try {
    fetch(`/api${path}`, {
      method: 'POST',
      keepalive: true,
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).catch(() => {});
  } catch {
    // The page is going away; nothing more to do.
  }
}

export class PlayerEngine {
  constructor({
    audio,
    request = api,
    settings = PLAYER_DEFAULTS,
    timers = browserTimers,
    mediaSession = browserMediaSession(),
    MediaMetadata = globalThis.MediaMetadata,
    leaveRequest = sendWhileLeaving,
    now = () => Date.now(),
  }) {
    this.audio = audio;
    this.request = request;
    this.settings = settings;
    this.timers = timers;
    this.mediaSession = mediaSession;
    this.MediaMetadata = MediaMetadata;
    this.leaveRequest = leaveRequest;
    this.now = now;

    this.state = {
      session: null, // what the server said about the book playing
      time: 0, // seconds into the book
      playing: false,
      loading: false,
      error: null,
      note: null,
      speed: settings.speed,
      sleep: null, // { mode: 'minutes', remaining } or { mode: 'chapter', end }
    };
    this.listeners = new Set();
    this.track = 0; // which audio file is loaded
    this.pendingSeek = null; // seconds into that file, applied once it loads
    this.listened = 0; // seconds listened since the last save
    this.sinceSave = 0;
    this.pausedAt = null;
    this.unlocking = false;
    this.interval = null;
    this.saveTimer = null;
    this.saving = null;
    this.saveAgain = false;
    this.speedTimer = null;

    this.subscribe = this.subscribe.bind(this);
    this.getState = this.getState.bind(this);
    this.listen();
    this.connectLockScreen();
  }

  // --- state for the screens -------------------------------------------------

  subscribe(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  getState() {
    return this.state;
  }

  set(patch) {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((listener) => listener());
  }

  clearNote() {
    this.set({ note: null, error: null });
  }

  // --- settings ----------------------------------------------------------------

  // Use these amounts from now on (the screens redraw with them).
  useSettings(settings) {
    this.settings = { ...PLAYER_DEFAULTS, ...settings };
    if (!this.state.session) this.set({ speed: this.settings.speed });
    else this.set({});
  }

  // The settings saved with the account; the defaults stay if they can't be read.
  async loadSettings() {
    try {
      const r = await this.request('/me/settings');
      if (r && r.player) this.useSettings(fromServer(r.player));
    } catch {
      // Keep the defaults.
    }
  }

  // --- the timeline ----------------------------------------------------------

  currentTime() {
    const session = this.state.session;
    if (!session) return 0;
    const track = session.tracks[this.track];
    const inTrack = this.pendingSeek ?? (this.audio.currentTime || 0);
    return (track ? track.start_offset : 0) + inTrack;
  }

  chapterIndex() {
    const session = this.state.session;
    return session ? chapterIndexAt(session.chapters, this.currentTime()) : 0;
  }

  loadAt(t, autoplay) {
    const { tracks } = this.state.session;
    const i = trackAt(tracks, t);
    this.track = i;
    this.pendingSeek = Math.max(0, t - tracks[i].start_offset);
    this.unlocking = false;
    this.audio.src = tracks[i].url;
    this.applySpeed();
    if (autoplay) this.playAudio();
  }

  seekTo(t) {
    const session = this.state.session;
    if (!session) return;
    const target = clamp(t, 0, session.duration);
    const i = trackAt(session.tracks, target);
    const inTrack = target - session.tracks[i].start_offset;
    if (i !== this.track) {
      this.loadAt(target, this.state.playing);
    } else if (this.pendingSeek !== null) {
      this.pendingSeek = inTrack;
    } else {
      this.audio.currentTime = inTrack;
    }
    this.set({ time: target });
    this.showPosition();
    if (!this.state.playing) this.saveSoon();
  }

  skip(seconds) {
    this.seekTo(this.currentTime() + seconds);
  }

  rewind(seconds = this.settings.rewindSeconds) {
    this.skip(-seconds);
  }

  forward(seconds = this.settings.forwardSeconds) {
    this.skip(seconds);
  }

  previousChapter() {
    const session = this.state.session;
    if (!session) return;
    this.seekTo(
      previousChapterTarget(session.chapters, this.currentTime(), this.settings.restartChapterAfterSeconds),
    );
  }

  nextChapter() {
    const session = this.state.session;
    if (!session) return;
    const target = nextChapterTarget(session.chapters, this.currentTime());
    if (target !== null) this.seekTo(target);
  }

  // --- playing ---------------------------------------------------------------

  sessionBody() {
    return { mime_types: playableTypes(this.audio), can_play_hls: canPlayHls(this.audio) };
  }

  // Start a book where you left off, or `at` seconds in; `autoplay: false`
  // loads it paused (the pop-out window when the book wasn't playing).
  async start(itemId, { at = null, autoplay = true } = {}) {
    if (this.state.session && this.state.session.item_id === itemId) {
      if (at !== null) this.seekTo(at);
      if (autoplay) this.play();
      return;
    }
    if (autoplay && !this.state.session && !this.audio.src) {
      this.unlocking = true;
      this.audio.src = SILENCE;
      this.playAudio(true);
    }
    if (this.state.session) await this.closeSession();
    this.set({ loading: true, error: null, note: null });
    try {
      const session = await this.request(`/items/${itemId}/play`, { method: 'POST', body: this.sessionBody() });
      this.listened = 0;
      this.sinceSave = 0;
      this.pausedAt = null;
      const speed = typeof session.speed === 'number' ? session.speed : this.settings.speed;
      const startAt = at === null ? session.start_time : clamp(at, 0, session.duration);
      this.set({ session, time: startAt, loading: false, speed });
      this.showOnLockScreen();
      this.loadAt(startAt, autoplay);
    } catch (e) {
      this.unlocking = false;
      this.set({ loading: false, error: e.message });
    }
  }

  playAudio(quiet = false) {
    let attempt;
    try {
      attempt = this.audio.play();
    } catch (e) {
      attempt = Promise.reject(e);
    }
    if (attempt && attempt.catch) {
      attempt.catch((e) => {
        if (quiet || (e && e.name === 'AbortError')) return;
        if (e && e.name === 'NotAllowedError') this.set({ playing: false, note: 'Press play to start.' });
        else this.set({ playing: false, error: "This audio couldn't be played." });
      });
    }
  }

  play() {
    if (!this.state.session) return;
    const pausedFor = this.pausedAt === null ? 0 : (this.now() - this.pausedAt) / 1000;
    this.pausedAt = null;
    this.playAudio();
    if (pausedFor >= CHECK_ELSEWHERE_AFTER_SECONDS) this.checkElsewhere();
  }

  pause() {
    this.audio.pause();
  }

  toggle() {
    if (this.state.playing) this.pause();
    else this.play();
  }

  // Another device may have listened on while this one was paused.
  async checkElsewhere() {
    const sessionId = this.state.session && this.state.session.session_id;
    if (!sessionId) return;
    try {
      const r = await this.request(`/play/${sessionId}/place`);
      if (!this.state.session || this.state.session.session_id !== sessionId) return;
      if (r && r.moved && r.progress) {
        const t = r.progress.current_time;
        this.seekTo(t);
        this.set({ note: `Picked up at ${formatClock(t)}, where you stopped on another device.` });
      }
    } catch (e) {
      if (e && e.status === 404) this.renewSession();
    }
  }

  // --- speed -----------------------------------------------------------------

  applySpeed() {
    this.audio.playbackRate = this.state.speed;
    this.audio.defaultPlaybackRate = this.state.speed;
  }

  setSpeed(speed) {
    this.set({ speed: roundSpeed(clamp(speed, 0.5, 3)) });
    this.applySpeed();
    this.showPosition();
    this.rememberSpeedSoon();
  }

  // A second after the speed stops changing, keep it: for this book, or as
  // the usual speed when Settings says not to remember it per book.
  rememberSpeedSoon() {
    const session = this.state.session;
    if (!session) return;
    if (this.speedTimer !== null) this.timers.clearTimeout(this.speedTimer);
    this.speedTimer = this.timers.setTimeout(() => {
      this.speedTimer = null;
      this.rememberSpeed(session.item_id, this.state.speed);
    }, 1000);
  }

  rememberSpeed(itemId, speed) {
    const done = this.settings.rememberSpeedPerBook
      ? this.request(`/items/${itemId}/speed`, { method: 'PUT', body: { speed } })
      : this.request('/me/settings', { method: 'PATCH', body: { player: { speed } } }).then(() => {
          this.settings = { ...this.settings, speed };
        });
    return done.catch(() => {});
  }

  faster() {
    this.setSpeed(stepSpeed(this.state.speed, this.settings.speedStep, 1));
  }

  slower() {
    this.setSpeed(stepSpeed(this.state.speed, this.settings.speedStep, -1));
  }

  // --- sleep timer -----------------------------------------------------------

  setSleep(choice) {
    this.audio.volume = 1;
    if (choice === null) {
      this.set({ sleep: null });
    } else if (choice === 'chapter') {
      const session = this.state.session;
      if (!session) return;
      this.set({ sleep: { mode: 'chapter', end: session.chapters[this.chapterIndex()].end } });
    } else {
      this.set({ sleep: { mode: 'minutes', remaining: choice * 60 } });
    }
  }

  // Seconds of listening left before the sleep timer pauses.
  sleepRemaining() {
    const sleep = this.state.sleep;
    if (!sleep) return null;
    if (sleep.mode === 'minutes') return sleep.remaining;
    return Math.max(0, (sleep.end - this.currentTime()) / this.state.speed);
  }

  // A tap on the timer adds the shortest choice.
  addSleepTime() {
    const remaining = this.sleepRemaining();
    if (remaining === null) return;
    this.audio.volume = 1;
    this.set({ sleep: { mode: 'minutes', remaining: remaining + this.settings.sleepMinutes[0] * 60 } });
  }

  sleepNow(at = null) {
    this.set({ sleep: null, note: 'The sleep timer paused the book.' });
    this.audio.pause();
    this.audio.volume = 1;
    if (at !== null) this.seekTo(at);
  }

  // --- every second while playing ------------------------------------------------

  tick() {
    if (!this.state.playing || !this.state.session) return;
    this.listened += 1;
    this.sinceSave += 1;
    const sleep = this.state.sleep;
    if (sleep && sleep.mode === 'minutes') {
      const remaining = sleep.remaining - 1;
      if (remaining <= 0) {
        this.sleepNow();
        return;
      }
      this.set({ sleep: { ...sleep, remaining } });
    }
    const remaining = this.sleepRemaining();
    if (remaining !== null) this.audio.volume = sleepVolume(remaining, this.settings.sleepFadeSeconds);
    this.set({ time: this.currentTime() });
    this.showPosition();
    if (this.sinceSave >= this.settings.saveEverySeconds) this.save();
  }

  startTicking() {
    if (this.interval === null) this.interval = this.timers.setInterval(() => this.tick(), 1000);
  }

  stopTicking() {
    if (this.interval !== null) this.timers.clearInterval(this.interval);
    this.interval = null;
  }

  // --- saving your place -----------------------------------------------------

  placeBody() {
    const session = this.state.session;
    return {
      current_time: Math.round(this.currentTime() * 100) / 100,
      time_listened: this.listened,
      duration: session ? session.duration : 0,
    };
  }

  save() {
    const session = this.state.session;
    if (!session) return Promise.resolve();
    if (this.saving) {
      this.saveAgain = true; // the place moved on while a save was on its way
      return this.saving;
    }
    const body = this.placeBody();
    this.listened = 0;
    this.sinceSave = 0;
    this.saving = this.request(`/play/${session.session_id}/save`, { method: 'POST', body })
      .then((r) => {
        if (r && r.open === false) return this.renewSession();
        return null;
      })
      .catch((e) => {
        if (e && e.status === 404) return this.renewSession();
        if (e && e.status === 401) {
          this.set({ error: e.message });
          return null;
        }
        this.listened += body.time_listened; // try again with the next save
        return null;
      })
      .finally(() => {
        this.saving = null;
        if (this.saveAgain) {
          this.saveAgain = false;
          this.save();
        }
      });
    return this.saving;
  }

  saveSoon() {
    if (this.saveTimer !== null) this.timers.clearTimeout(this.saveTimer);
    this.saveTimer = this.timers.setTimeout(() => {
      this.saveTimer = null;
      this.save();
    }, 2000);
  }

  // Audiobookshelf forgot the session (it restarted): start a new one where
  // we are. The place was already saved, so ABS starts it at the same spot.
  async renewSession() {
    const old = this.state.session;
    if (!old) return;
    try {
      const fresh = await this.request(`/items/${old.item_id}/play`, { method: 'POST', body: this.sessionBody() });
      if (!this.state.session || this.state.session.session_id !== old.session_id) return;
      const at = this.currentTime();
      const urls = (s) => s.tracks.map((t) => t.url).join(' ');
      const sameAudio = !fresh.converted && !old.converted && urls(fresh) === urls(old);
      this.set({ session: fresh });
      if (!sameAudio) this.loadAt(at, this.state.playing);
    } catch (e) {
      this.set({ error: e.message });
    }
  }

  // Stop and end the session (another book, or signing out).
  async closeSession() {
    const session = this.state.session;
    if (!session) return;
    const body = this.placeBody();
    this.stopTicking();
    this.set({ session: null, playing: false, time: 0, sleep: null });
    this.audio.pause();
    this.audio.volume = 1;
    try {
      await this.request(`/play/${session.session_id}/close`, { method: 'POST', body });
    } catch {
      // The place was saved at the last save; nothing more to do.
    }
  }

  // The page is closing: send the last place on its way.
  leave() {
    const session = this.state.session;
    if (!session) return;
    this.leaveRequest(`/play/${session.session_id}/close`, this.placeBody());
  }

  // --- the audio element's events ------------------------------------------------

  listen() {
    const on = (name, fn) =>
      this.audio.addEventListener(name, () => {
        if (this.unlocking || !this.state.session) return;
        fn();
      });
    on('loadedmetadata', () => {
      if (this.pendingSeek !== null) {
        this.audio.currentTime = this.pendingSeek;
        this.pendingSeek = null;
      }
      this.applySpeed();
    });
    on('timeupdate', () => {
      const t = this.currentTime();
      const sleep = this.state.sleep;
      if (sleep && sleep.mode === 'chapter' && this.state.playing && t >= sleep.end - 0.05) {
        this.sleepNow(sleep.end);
        return;
      }
      this.set({ time: t });
    });
    on('play', () => {
      this.set({ playing: true, error: null });
      this.startTicking();
      this.setLockScreenState('playing');
    });
    on('pause', () => {
      this.stopTicking();
      this.pausedAt = this.now();
      this.set({ playing: false, time: this.currentTime() });
      this.setLockScreenState('paused');
      this.save();
    });
    on('ended', () => this.ended());
    on('error', () => {
      this.stopTicking();
      this.set({
        playing: false,
        error: "This audio couldn't be played. Your browser may not handle its file type.",
      });
    });
  }

  ended() {
    const session = this.state.session;
    this.pausedAt = null;
    if (this.track < session.tracks.length - 1) {
      this.loadAt(session.tracks[this.track + 1].start_offset, true);
      return;
    }
    this.stopTicking();
    this.set({ playing: false, time: session.duration, note: "That's the end of the book." });
    this.save();
  }

  // --- headphones, the car and the lock screen ---------------------------------------

  connectLockScreen() {
    const ms = this.mediaSession;
    if (!ms || !ms.setActionHandler) return;
    const handle = (action, fn) => {
      try {
        ms.setActionHandler(action, fn);
      } catch {
        // This browser doesn't offer that button.
      }
    };
    const byChapter = () => this.settings.headphoneButtons === 'chapter';
    handle('play', () => this.play());
    handle('pause', () => this.pause());
    handle('seekbackward', () => this.rewind());
    handle('seekforward', () => this.forward());
    handle('previoustrack', () => (byChapter() ? this.previousChapter() : this.rewind()));
    handle('nexttrack', () => (byChapter() ? this.nextChapter() : this.forward()));
    handle('seekto', (details) => {
      if (details && typeof details.seekTime === 'number') this.seekTo(details.seekTime);
    });
  }

  showOnLockScreen() {
    const ms = this.mediaSession;
    const session = this.state.session;
    if (!ms || !session || !this.MediaMetadata) return;
    try {
      const artwork = session.cover
        ? [{ src: `${session.cover}&width=512`, sizes: '512x512', type: 'image/webp' }]
        : [];
      ms.metadata = new this.MediaMetadata({ title: session.title, artist: session.author, artwork });
    } catch {
      // Not shown on the lock screen; playing still works.
    }
  }

  setLockScreenState(state) {
    if (this.mediaSession) {
      try {
        this.mediaSession.playbackState = state;
      } catch {
        // ignore
      }
    }
    this.showPosition();
  }

  showPosition() {
    const ms = this.mediaSession;
    const session = this.state.session;
    if (!ms || !ms.setPositionState || !session || !session.duration) return;
    try {
      ms.setPositionState({
        duration: session.duration,
        playbackRate: this.state.speed,
        position: clamp(this.currentTime(), 0, session.duration),
      });
    } catch {
      // ignore
    }
  }
}
