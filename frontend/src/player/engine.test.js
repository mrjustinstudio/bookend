import { describe, expect, it, vi } from 'vitest';
import { SILENCE } from './engine.js';
import { armada, FakeAudio, makeEngine } from './testing.js';
import {
  canPlayHls,
  chapterIndexAt,
  nextChapterTarget,
  playableTypes,
  previousChapterTarget,
  sleepVolume,
  stepSpeed,
  trackAt,
} from './timeline.js';

const saves = (server) => server.calls.filter((c) => c.path.endsWith('/save'));

describe('the timeline', () => {
  const book = armada();

  it('finds the file and chapter for a place in the book', () => {
    expect(trackAt(book.tracks, 0)).toBe(0);
    expect(trackAt(book.tracks, 150)).toBe(1);
    expect(trackAt(book.tracks, 200)).toBe(2);
    expect(chapterIndexAt(book.chapters, 59.9)).toBe(0);
    expect(chapterIndexAt(book.chapters, 60)).toBe(1);
  });

  it('goes back to the chapter start, or the chapter before when just started', () => {
    expect(previousChapterTarget(book.chapters, 150, 3)).toBe(60);
    expect(previousChapterTarget(book.chapters, 62, 3)).toBe(0);
    expect(previousChapterTarget(book.chapters, 2, 3)).toBe(0);
    expect(nextChapterTarget(book.chapters, 150)).toBe(160);
    expect(nextChapterTarget(book.chapters, 200)).toBeNull();
  });

  it('steps the speed between 0.5× and 3×', () => {
    expect(stepSpeed(1, 0.1, 1)).toBe(1.1);
    expect(stepSpeed(1.1, 0.1, 1)).toBe(1.2);
    expect(stepSpeed(2.95, 0.1, 1)).toBe(3);
    expect(stepSpeed(0.55, 0.1, -1)).toBe(0.5);
  });

  it('fades the sound over the sleep timer’s last seconds', () => {
    expect(sleepVolume(60, 30)).toBe(1);
    expect(sleepVolume(15, 30)).toBe(0.5);
    expect(sleepVolume(0, 30)).toBe(0);
    expect(sleepVolume(5, 0)).toBe(1);
  });

  it('asks the device which audio types it plays', () => {
    const audio = new FakeAudio();
    expect(playableTypes(audio)).toEqual(['audio/mpeg', 'audio/mp4']);
    expect(canPlayHls(audio)).toBe(false);
  });
});

describe('the player', () => {
  it('starts where you stopped, in the right file', async () => {
    const { engine, audio, server } = makeEngine();
    await engine.start('item-armada');
    expect(server.calls[0]).toEqual({
      path: '/items/item-armada/play',
      method: 'POST',
      body: { mime_types: ['audio/mpeg', 'audio/mp4'], can_play_hls: false },
    });
    expect(audio.src).toBe('/api/items/item-armada/audio/101');
    audio.emit('loadedmetadata');
    expect(audio.currentTime).toBe(50);
    expect(engine.getState().playing).toBe(true);
    expect(engine.currentTime()).toBe(150);
  });

  it('claims the speaker with silence before asking the server', async () => {
    const { engine, audio } = makeEngine();
    const started = engine.start('item-armada');
    expect(audio.src).toBe(SILENCE);
    expect(engine.getState().playing).toBe(false);
    await started;
    expect(audio.src).toBe('/api/items/item-armada/audio/101');
  });

  it('says why a book won’t play', async () => {
    const { engine } = makeEngine({
      replies: {
        'POST /items/item-rama/play': () => {
          throw Object.assign(new Error('This book has no audio to play.'), { status: 409 });
        },
      },
    });
    await engine.start('item-rama');
    expect(engine.getState().error).toBe('This book has no audio to play.');
    expect(engine.getState().session).toBeNull();
  });

  it('seeks within a file and across files', async () => {
    const { engine, audio } = makeEngine();
    await engine.start('item-armada');
    audio.emit('loadedmetadata');
    engine.seekTo(180);
    expect(audio.currentTime).toBe(80);
    engine.seekTo(250);
    expect(audio.src).toBe('/api/items/item-armada/audio/102');
    audio.emit('loadedmetadata');
    expect(audio.currentTime).toBe(50);
    expect(engine.currentTime()).toBe(250);
    expect(engine.getState().playing).toBe(true);
  });

  it('rewinds 10 s and skips 30 s, never past the ends', async () => {
    const { engine, audio } = makeEngine();
    await engine.start('item-armada');
    audio.emit('loadedmetadata');
    engine.forward();
    expect(engine.currentTime()).toBe(180);
    engine.rewind();
    expect(engine.currentTime()).toBe(170);
    engine.rewind(500);
    expect(engine.currentTime()).toBe(0);
    engine.forward(1000);
    expect(engine.currentTime()).toBe(300);
  });

  it('moves between chapters', async () => {
    const { engine } = makeEngine();
    await engine.start('item-armada');
    engine.previousChapter(); // 90 s into "Two": back to its start
    expect(engine.currentTime()).toBe(60);
    engine.previousChapter(); // at its start: to "One"
    expect(engine.currentTime()).toBe(0);
    engine.nextChapter();
    engine.nextChapter();
    expect(engine.currentTime()).toBe(160);
    engine.nextChapter(); // the last chapter: stays
    expect(engine.currentTime()).toBe(160);
  });

  it('plays the next file when one ends, and stops at the end of the book', async () => {
    const { engine, audio, server } = makeEngine();
    await engine.start('item-armada');
    audio.emit('loadedmetadata');
    audio.currentTime = 100;
    audio.emit('ended');
    expect(audio.src).toBe('/api/items/item-armada/audio/102');
    expect(engine.getState().playing).toBe(true);
    audio.emit('loadedmetadata');
    audio.currentTime = 100;
    audio.pause();
    audio.emit('ended');
    expect(engine.getState().playing).toBe(false);
    expect(engine.getState().note).toBe("That's the end of the book.");
    await vi.waitFor(() => expect(saves(server).at(-1).body.current_time).toBe(300));
  });

  it('saves the place and listening time every 15 s and on pause', async () => {
    const { engine, audio, server } = makeEngine();
    await engine.start('item-armada');
    audio.emit('loadedmetadata');
    for (let i = 0; i < 14; i += 1) engine.tick();
    expect(saves(server)).toHaveLength(0);
    engine.tick();
    expect(saves(server)[0]).toEqual({
      path: '/play/play-1/save',
      method: 'POST',
      body: { current_time: 150, time_listened: 15, duration: 300 },
    });
    audio.currentTime = 55;
    engine.tick();
    engine.pause(); // while the first save is still on its way
    await vi.waitFor(() => expect(saves(server)).toHaveLength(2));
    expect(saves(server)[1].body).toEqual({ current_time: 155, time_listened: 1, duration: 300 });
  });

  it('starts a new session when Audiobookshelf forgot the old one', async () => {
    const { engine, audio, server } = makeEngine({ replies: { 'POST /play/play-1/save': { open: false } } });
    await engine.start('item-armada');
    const src = audio.src;
    await engine.save();
    expect(engine.getState().session.session_id).toBe('play-2');
    expect(server.calls.filter((c) => c.path.endsWith('/play'))).toHaveLength(2);
    expect(audio.src).toBe(src); // the same files: nothing reloads
  });

  it('starts a new session when Bookend says the old one ended', async () => {
    const { engine } = makeEngine({
      replies: {
        'POST /play/play-1/save': () => {
          throw Object.assign(new Error('That listening session has ended.'), { status: 404 });
        },
      },
    });
    await engine.start('item-armada');
    await engine.save();
    expect(engine.getState().session.session_id).toBe('play-2');
  });

  it('keeps listening time when a save fails, for the next save', async () => {
    let fail = true;
    const { engine, server } = makeEngine({
      replies: {
        'POST /play/play-1/save': () => {
          if (fail) throw Object.assign(new Error('offline'), { status: 502 });
          return { open: true };
        },
      },
    });
    await engine.start('item-armada');
    for (let i = 0; i < 15; i += 1) engine.tick();
    await vi.waitFor(() => expect(engine.saving).toBeNull());
    expect(saves(server)).toHaveLength(1);
    fail = false;
    await engine.save();
    expect(saves(server)[1].body.time_listened).toBe(15);
  });

  it('changes speed in steps', async () => {
    const { engine, audio } = makeEngine();
    await engine.start('item-armada');
    for (let i = 0; i < 5; i += 1) engine.faster();
    expect(engine.getState().speed).toBe(1.5);
    expect(audio.playbackRate).toBe(1.5);
    for (let i = 0; i < 20; i += 1) engine.slower();
    expect(engine.getState().speed).toBe(0.5);
    engine.setSpeed(5);
    expect(engine.getState().speed).toBe(3);
  });

  it('has a sleep timer that fades out, then pauses', async () => {
    const { engine, audio } = makeEngine();
    await engine.start('item-armada');
    engine.setSleep(1);
    for (let i = 0; i < 45; i += 1) engine.tick();
    expect(engine.sleepRemaining()).toBe(15);
    expect(audio.volume).toBe(0.5);
    for (let i = 0; i < 15; i += 1) engine.tick();
    expect(engine.getState().playing).toBe(false);
    expect(engine.getState().sleep).toBeNull();
    expect(engine.getState().note).toBe('The sleep timer paused the book.');
    expect(audio.volume).toBe(1);
  });

  it('adds time to the sleep timer with a tap', async () => {
    const { engine } = makeEngine();
    await engine.start('item-armada');
    engine.setSleep(10);
    engine.addSleepTime();
    expect(engine.sleepRemaining()).toBe(15 * 60);
    engine.setSleep(null);
    expect(engine.getState().sleep).toBeNull();
  });

  it('can sleep at the end of the chapter', async () => {
    const { engine, audio } = makeEngine();
    await engine.start('item-armada');
    audio.emit('loadedmetadata');
    engine.setSleep('chapter');
    expect(engine.sleepRemaining()).toBe(10);
    engine.setSpeed(2);
    expect(engine.sleepRemaining()).toBe(5);
    audio.currentTime = 60.02; // 160.02 s: "Two" is over
    audio.emit('timeupdate');
    expect(engine.getState().playing).toBe(false);
    expect(engine.currentTime()).toBe(160);
    expect(engine.getState().sleep).toBeNull();
  });

  it('picks up where another device stopped, after a pause', async () => {
    const { engine, advance, server } = makeEngine({
      replies: { 'GET /play/play-1/place': { moved: true, progress: { current_time: 250 } } },
    });
    await engine.start('item-armada');
    engine.pause();
    advance(5_000);
    engine.play(); // a short pause: no check
    expect(server.calls.some((c) => c.path.endsWith('/place'))).toBe(false);
    engine.pause();
    advance(30_000);
    engine.play();
    await vi.waitFor(() => expect(engine.getState().note).toMatch(/another device/));
    expect(engine.getState().note).toBe('Picked up at 4:10, where you stopped on another device.');
    expect(engine.currentTime()).toBe(250);
  });

  it('closes the old session when you start another book', async () => {
    const { engine, server } = makeEngine();
    await engine.start('item-armada');
    await engine.start('item-armada'); // the same book: keeps going
    expect(server.calls.filter((c) => c.path.endsWith('/play'))).toHaveLength(1);
    await engine.start('item-phm');
    const paths = server.calls.map((c) => `${c.method} ${c.path}`);
    expect(paths).toContain('POST /play/play-1/close');
    expect(paths.at(-1)).toBe('POST /items/item-phm/play');
    expect(engine.getState().session.item_id).toBe('item-phm');
  });

  it('sends the last place when the page closes', async () => {
    const { engine, leaveRequest } = makeEngine();
    await engine.start('item-armada');
    engine.tick();
    engine.leave();
    expect(leaveRequest).toHaveBeenCalledWith('/play/play-1/close', {
      current_time: 150,
      time_listened: 1,
      duration: 300,
    });
  });

  it('answers headphone, car and lock-screen buttons', async () => {
    const handlers = {};
    const lockScreen = {
      setActionHandler: (action, fn) => {
        handlers[action] = fn;
      },
      setPositionState: vi.fn(),
      metadata: null,
      playbackState: 'none',
    };
    class Meta {
      constructor(data) {
        Object.assign(this, data);
      }
    }
    const { engine } = makeEngine({ mediaSession: lockScreen, MediaMetadata: Meta });
    await engine.start('item-armada');
    expect(lockScreen.metadata.title).toBe('Armada');
    expect(lockScreen.metadata.artist).toBe('Ernest Cline');
    expect(lockScreen.metadata.artwork[0].src).toBe('/api/items/item-armada/cover?v=1&width=512');
    handlers.nexttrack();
    expect(engine.currentTime()).toBe(180);
    handlers.previoustrack();
    expect(engine.currentTime()).toBe(170);
    handlers.seekto({ seekTime: 20 });
    expect(engine.currentTime()).toBe(20);
    handlers.pause();
    expect(engine.getState().playing).toBe(false);
    expect(lockScreen.playbackState).toBe('paused');
    expect(lockScreen.setPositionState).toHaveBeenCalled();
  });

  it('can make next and previous change chapter instead', async () => {
    const handlers = {};
    const lockScreen = { setActionHandler: (action, fn) => { handlers[action] = fn; } };
    const { engine } = makeEngine({ mediaSession: lockScreen, settings: { headphoneButtons: 'chapter' } });
    await engine.start('item-armada');
    handlers.nexttrack();
    expect(engine.currentTime()).toBe(160);
    handlers.previoustrack();
    expect(engine.currentTime()).toBe(60);
  });

  it('uses the settings saved with the account', async () => {
    const { engine } = makeEngine({
      replies: {
        'GET /me/settings': {
          player: { speed: 1.3, rewind_seconds: 20, forward_seconds: 45, headphone_buttons: 'chapter' },
        },
      },
    });
    await engine.loadSettings();
    expect(engine.settings.rewindSeconds).toBe(20);
    expect(engine.settings.headphoneButtons).toBe('chapter');
    expect(engine.settings.sleepMinutes).toEqual([5, 10, 15, 30, 45, 60]); // not saved: the default
    expect(engine.getState().speed).toBe(1.3);
    await engine.start('item-armada');
    engine.rewind();
    expect(engine.currentTime()).toBe(130);
    engine.forward();
    expect(engine.currentTime()).toBe(175);
  });

  it('keeps the defaults when the settings can’t be read', async () => {
    const { engine } = makeEngine();
    await engine.loadSettings();
    expect(engine.settings.rewindSeconds).toBe(10);
  });

  it('starts a book at the speed the server gives it', async () => {
    const { engine, audio } = makeEngine({
      replies: { 'POST /items/item-armada/play': armada({ speed: 1.75 }) },
    });
    await engine.start('item-armada');
    expect(engine.getState().speed).toBe(1.75);
    expect(audio.playbackRate).toBe(1.75);
  });

  it('remembers the speed for the book, a second after it stops changing', async () => {
    const { engine, server, timers } = makeEngine();
    await engine.start('item-armada');
    engine.faster();
    engine.faster();
    timers.runAll();
    const sent = server.calls.filter((c) => c.path.endsWith('/speed'));
    expect(sent).toEqual([{ path: '/items/item-armada/speed', method: 'PUT', body: { speed: 1.2 } }]);
  });

  it('keeps one usual speed when speeds aren’t remembered per book', async () => {
    const { engine, server, timers } = makeEngine({
      settings: { rememberSpeedPerBook: false },
      replies: { 'PATCH /me/settings': { player: {} } },
    });
    await engine.start('item-armada');
    engine.slower();
    timers.runAll();
    await vi.waitFor(() => expect(engine.settings.speed).toBe(0.9));
    const sent = server.calls.find((c) => c.path === '/me/settings');
    expect(sent).toEqual({ path: '/me/settings', method: 'PATCH', body: { player: { speed: 0.9 } } });
  });
});

