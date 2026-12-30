// Buttons shared by the player page and the player bar.

import {
  Pause,
  Play,
  RectangleHorizontal,
  RectangleVertical,
  RotateCcw,
  RotateCw,
  SkipBack,
  SkipForward,
  SquareArrowOutUpRight,
} from 'lucide-react';
import { t } from '../i18n.js';

// The player's icons are Lucide's, like the rest of Bookend (components/icons.jsx).
// Play, pause and the chapter skips are filled, so they read at a glance.
const solid = { fill: 'currentColor', 'aria-hidden': 'true', focusable: 'false' };

export function PlayIcon({ size = 24 }) {
  return <Play size={size} {...solid} />;
}

export function PauseIcon({ size = 24 }) {
  return <Pause size={size} {...solid} />;
}

export function PreviousChapterIcon({ size = 24 }) {
  return <SkipBack size={size} {...solid} />;
}

export function NextChapterIcon({ size = 24 }) {
  return <SkipForward size={size} {...solid} />;
}

// Open the pop-out player.
export function PopOutIcon({ size = 20 }) {
  return <SquareArrowOutUpRight size={size} aria-hidden="true" focusable="false" />;
}

// The shape the pop-out would change to: a wide or a tall window.
export function LayoutIcon({ wide, size = 20 }) {
  const Shape = wide ? RectangleHorizontal : RectangleVertical;
  return <Shape size={size} aria-hidden="true" focusable="false" />;
}

// A round arrow with the number of seconds inside.
export function JumpIcon({ seconds, back, size = 28 }) {
  const Shape = back ? RotateCcw : RotateCw;
  return (
    <span aria-hidden="true" className="relative inline-flex items-center justify-center" style={{ width: size, height: size }}>
      <Shape size={size} strokeWidth={1.75} focusable="false" />
      <span className="absolute font-semibold leading-none" style={{ fontSize: Math.round(size * 0.3) }}>{seconds}</span>
    </span>
  );
}

export function IconButton({ label, onClick, children, className = '', disabled = false }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick} disabled={disabled}
      className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-full p-2 text-zinc-200 hover:bg-zinc-800 hover:text-zinc-50 disabled:opacity-40 ${className}`}>
      {children}
    </button>
  );
}

export function PlayPauseButton({ playing, onClick, size = 28, className = '' }) {
  return (
    <button type="button" aria-label={playing ? t('Pause') : t('Play')} onClick={onClick}
      className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-full bg-sky-500 text-zinc-950 hover:bg-(--btn-hover) ${className}`}>
      {playing ? <PauseIcon size={size} /> : <PlayIcon size={size} />}
    </button>
  );
}

// 1.0×, 1.25×
export function formatSpeed(speed) {
  return `${Number.isInteger(Math.round(speed * 100) / 10) ? speed.toFixed(1) : speed.toFixed(2)}×`;
}
