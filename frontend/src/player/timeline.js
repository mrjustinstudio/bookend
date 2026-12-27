// A book is one timeline, even when it is many audio files. These helpers
// turn a place in the book into a file and a chapter, and back.

import { SPEED_MAX, SPEED_MIN } from './settings.js';

export const HLS_TYPE = 'application/vnd.apple.mpegurl';

// Audio types Audiobookshelf may hold. The device says which it can play;
// ABS converts the rest while they play, if the device can play HLS.
export const AUDIO_TYPES = [
  'audio/mpeg',
  'audio/mp4',
  'audio/aac',
  'audio/flac',
  'audio/ogg',
  'audio/webm',
  'audio/wav',
  'audio/x-aiff',
  'audio/x-matroska',
  'audio/x-ms-wma',
  'audio/amr-wb',
  'audio/x-caf',
];

export function clamp(value, low, high) {
  return Math.min(high, Math.max(low, value));
}

// Index of the last entry starting at or before `t`.
function lastStartingBy(list, t, startOf) {
  let found = 0;
  for (let i = 0; i < list.length; i += 1) {
    if (startOf(list[i]) <= t + 1e-6) found = i;
  }
  return found;
}

export function trackAt(tracks, t) {
  return lastStartingBy(tracks, t, (track) => track.start_offset);
}

export function chapterIndexAt(chapters, t) {
  return lastStartingBy(chapters, t, (chapter) => chapter.start);
}

// "Previous chapter": back to this chapter's start when you're more than
// `restartAfter` seconds in, otherwise to the chapter before.
export function previousChapterTarget(chapters, t, restartAfter) {
  if (!chapters.length) return 0;
  const i = chapterIndexAt(chapters, t);
  if (i === 0 || t - chapters[i].start > restartAfter) return chapters[i].start;
  return chapters[i - 1].start;
}

// "Next chapter": the next chapter's start, or null in the last one.
export function nextChapterTarget(chapters, t) {
  const i = chapterIndexAt(chapters, t);
  return i + 1 < chapters.length ? chapters[i + 1].start : null;
}

export function roundSpeed(speed) {
  return Math.round(speed * 100) / 100;
}

export function stepSpeed(speed, step, direction) {
  return roundSpeed(clamp(speed + step * direction, SPEED_MIN, SPEED_MAX));
}

// The sleep timer turns the sound down over its last `fadeSeconds`.
export function sleepVolume(remaining, fadeSeconds) {
  if (!fadeSeconds || remaining >= fadeSeconds) return 1;
  return clamp(remaining / fadeSeconds, 0, 1);
}

function canPlay(audio, type) {
  try {
    return Boolean(audio.canPlayType(type));
  } catch {
    return false;
  }
}

export function playableTypes(audio) {
  return AUDIO_TYPES.filter((type) => canPlay(audio, type));
}

export function canPlayHls(audio) {
  return canPlay(audio, HLS_TYPE);
}
