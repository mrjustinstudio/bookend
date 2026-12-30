// The player: one audio element playing a book as one timeline, with a
// listening session in Audiobookshelf (through Bookend) that keeps your
// place on every device. Music plays the same way: an album or a list of
// songs is one timeline, each song a chapter; no place is kept, and
// Navidrome is told what's playing and what was heard. A podcast episode
// plays like a book, with its own place (session.podcast, episode_id).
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
import { withBase } from '../base.js';
import { t } from '../i18n.js';

// A moment of silence. Phones only let sound start from a tap, and the
// book's address is only known after asking the server, so the tap first
// plays this to claim the speaker.
export const SILENCE = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
// After a pause this long, pressing play checks whether another device
// moved your place on meanwhile.
export const CHECK_ELSEWHERE_AFTER_SECONDS = 20;
// A song counts as heard after half of it, or four minutes (as other
// players count for Navidrome and Last.fm).
export const HEARD_AFTER_SECONDS = 240;

// A list of songs as a session the player understands.
export function musicSession({ key, title, author = '', cover = null, songs }) {
  let at = 0;
  const tracks = [];
  const chapters = [];
  songs.forEach((song, i) => {
    const duration = Number(song.duration) || 0;
    tracks.push({ index: i, start_offset: at, duration, mime_type: song.content_type || 'audio/mpeg', url: song.url });
    chapters.push({ id: i, start: at, end: at + duration, title: song.title, artist: song.artist });
    at += duration;
  });
  return {
    music: true,
    session_id: null,
    item_id: `music:${key}`,
    title,
    author,
    cover,
    duration: at,
    start_time: 0,
    converted: false,
    tracks,
    chapters,
    songs,
  };
}

// Where a session is started (and started again when Audiobookshelf forgets it).
export function playPath({ item_id: itemId, episode_id: episodeId }) {
  return episodeId ? `/podcasts/shows/${itemId}/episodes/${episodeId}/play` : `/items/${itemId}/play`;
}

// What's playing: 'music', 'episode' or 'book'.
function what(session) {
  if (session && session.music) return 'music';
  return session && session.podcast ? 'episode' : 'book';
}

function withSize(cover, width) {
  return `${cover}${cover.includes('?') ? '&' : '?'}width=${width}`;
}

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
    fetch(withBase(`/api${path}`), {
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
    this.heard = { track: -1, seconds: 0, told: false }; // music: the song playing, for Navidrome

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
    if (this.state.session.music) this.songStarted(i);
    this.pendingSeek = Math.max(0, t - tracks[i].start_offset);
    this.unlocking = false;
    this.audio.src = withBase(tracks[i].url);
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

  // --- music -------------------------------------------------------------------

  // Play a list of songs (an album, a playlist, search results) from song
  // `index`. The same list again just moves to that song.
  startMusic(list, { index = 0, autoplay = true } = {}) {
    const fresh = musicSession(list);
    if (!fresh.tracks.length) return;
    const at = fresh.tracks[clamp(index, 0, fresh.tracks.length - 1)].start_offset;
    const current = this.state.session;
    if (current && current.item_id === fresh.item_id && current.tracks.length === fresh.tracks.length) {
      this.seekTo(at);
      if (autoplay) this.play();
      return;
    }
    if (autoplay && !current && !this.audio.src) {
      this.unlocking = true;
      this.audio.src = SILENCE;
      this.playAudio(true);
    }
    const begin = () => {
      this.listened = 0;
      this.sinceSave = 0;
      this.pausedAt = null;
      this.set({ session: fresh, time: at, loading: false, error: null, note: null, speed: 1 });
      this.showOnLockScreen();
      this.loadAt(at, autoplay);
    };
    if (current) this.closeSession().then(begin);
    else begin();
  }

  songStarted(i) {
    if (this.heard.track === i) return;
    this.heard = { track: i, seconds: 0, told: false };
    const song = this.state.session.songs[i];
    if (song) this.request(`/music/played/${song.id}`, { method: 'POST', body: { submission: false } }).catch(() => {});
  }

  songTick() {
    const session = this.state.session;
    const song = session.songs[this.track];
    if (!song || this.heard.told || this.heard.track !== this.track) return;
    this.heard.seconds += 1;
    if (this.heard.seconds >= Math.min(HEARD_AFTER_SECONDS, (Number(song.duration) || 0) / 2)) {
      this.heard.told = true;
      this.request(`/music/played/${song.id}`, { method: 'POST', body: { submission: true } }).catch(() => {});
    }
  }

  // --- playing ---------------------------------------------------------------

  sessionBody() {
    return { mime_types: playableTypes(this.audio), can_play_hls: canPlayHls(this.audio) };
  }

  // Start a book where you left off, or `at` seconds in; `autoplay: false`
  // loads it paused (the pop-out window when the book wasn't playing).
  async start(itemId, { at = null, autoplay = true, episodeId = null } = {}) {
    const now = this.state.session;
    if (now && now.item_id === itemId && (now.episode_id || null) === episodeId) {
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
      const path = playPath({ item_id: itemId, episode_id: episodeId });
      const session = await this.request(path, { method: 'POST', body: this.sessionBody() });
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

  // A podcast episode, where you stopped in it on any device.
  startEpisode(itemId, episodeId, options = {}) {
    return this.start(itemId, { ...options, episodeId });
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
        if (e && e.name === 'NotAllowedError') this.set({ playing: false, note: t('Press play to start.') });
        else this.set({ playing: false, error: t("This audio couldn't be played.") });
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
        const at = r.progress.current_time;
        this.seekTo(at);
        this.set({ note: t('Picked up at {time}, where you stopped on another device.', { time: formatClock(at) }) });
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
    if (!session || session.music) return;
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
    const kind = what(this.state.session);
    const note = kind === 'music' ? t('The sleep timer paused the music.')
      : kind === 'episode' ? t('The sleep timer paused the episode.') : t('The sleep timer paused the book.');
    this.set({ sleep: null, note });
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
    if (this.state.session.music) this.songTick();
    else if (this.sinceSave >= this.settings.saveEverySeconds) this.save();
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
    if (!session || session.music) return Promise.resolve();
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
      const fresh = await this.request(playPath(old), { method: 'POST', body: this.sessionBody() });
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
    this.heard = { track: -1, seconds: 0, told: false };
    if (session.music) return;
    try {
      await this.request(`/play/${session.session_id}/close`, { method: 'POST', body });
    } catch {
      // The place was saved at the last save; nothing more to do.
    }
  }

  // The page is closing: send the last place on its way.
  leave() {
    const session = this.state.session;
    if (!session || session.music) return;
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
        error: t("This audio couldn't be played. Your browser may not handle its file type."),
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
    const kind = what(session);
    const note = kind === 'music' ? t("That's the end of the list.")
      : kind === 'episode' ? t("That's the end of the episode.") : t("That's the end of the book.");
    this.set({ playing: false, time: session.duration, note });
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
    const byChapter = () => this.settings.headphoneButtons === 'chapter' || Boolean(this.state.session?.music);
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
        ? [{ src: withBase(withSize(session.cover, 512)), sizes: '512x512', type: session.music ? 'image/jpeg' : 'image/webp' }]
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
