// The player's amounts. These are the approved design's defaults; each one
// can be changed on the Settings page, and is saved with the account so
// every device uses it.

export const SPEED_MIN = 0.5;
export const SPEED_MAX = 3.0;

export const PLAYER_DEFAULTS = {
  speed: 1.0,
  speedStep: 0.1,
  rememberSpeedPerBook: true,
  rewindSeconds: 10,
  forwardSeconds: 30,
  doubleTapForwardSeconds: 30, // 0 turns it off
  doubleTapBackSeconds: 10, // 0 turns it off
  restartChapterAfterSeconds: 3, // "Previous chapter" restarts this chapter when you're further in
  headphoneButtons: 'skip', // next/previous on headphones and the lock screen: 'skip' seconds or 'chapter'
  sleepMinutes: [5, 10, 15, 30, 45, 60], // plus "end of chapter"
  sleepFadeSeconds: 30,
  saveEverySeconds: 15,
};

// The server's names for the same settings.
const SERVER_NAMES = {
  speed: 'speed',
  speed_step: 'speedStep',
  remember_speed_per_book: 'rememberSpeedPerBook',
  rewind_seconds: 'rewindSeconds',
  forward_seconds: 'forwardSeconds',
  double_tap_forward_seconds: 'doubleTapForwardSeconds',
  double_tap_back_seconds: 'doubleTapBackSeconds',
  restart_chapter_after_seconds: 'restartChapterAfterSeconds',
  headphone_buttons: 'headphoneButtons',
  sleep_minutes: 'sleepMinutes',
  sleep_fade_seconds: 'sleepFadeSeconds',
  save_every_seconds: 'saveEverySeconds',
};

export function fromServer(player) {
  const out = {};
  Object.entries(player || {}).forEach(([key, value]) => {
    if (SERVER_NAMES[key]) out[SERVER_NAMES[key]] = value;
  });
  return out;
}
