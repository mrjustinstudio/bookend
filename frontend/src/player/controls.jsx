// Buttons shared by the player page and the player bar.

function Svg({ children, size = 24 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      {children}
    </svg>
  );
}

export function PlayIcon({ size }) {
  return <Svg size={size}><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z" /></Svg>;
}

export function PauseIcon({ size }) {
  return <Svg size={size}><path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" /></Svg>;
}

export function PreviousChapterIcon({ size }) {
  return <Svg size={size}><path d="M6 5h2v14H6zM20 5.5v13a1 1 0 0 1-1.5.86L9.5 13.7a1 1 0 0 1 0-1.72l9-5.62A1 1 0 0 1 20 5.5z" /></Svg>;
}

export function NextChapterIcon({ size }) {
  return <Svg size={size}><path d="M16 5h2v14h-2zM4 5.5v13a1 1 0 0 0 1.5.86l9-5.62a1 1 0 0 0 0-1.72l-9-5.62A1 1 0 0 0 4 5.5z" /></Svg>;
}

// A box with an arrow leaving it: open the pop-out player.
export function PopOutIcon({ size = 22 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M14 4h6v6M20 4l-8 8" />
      <path d="M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10" />
    </svg>
  );
}

// The shape the pop-out would change to: a wide or a tall window.
export function LayoutIcon({ wide, size = 22 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinejoin="round" aria-hidden="true">
      {wide ? <rect x="2.5" y="7" width="19" height="10" rx="1.5" /> : <rect x="7" y="2.5" width="10" height="19" rx="1.5" />}
      {wide ? <path d="M6 10.5h4M6 13.5h7" strokeLinecap="round" /> : <path d="M10 6.5h4M10 9.5h4" strokeLinecap="round" />}
    </svg>
  );
}

// A round arrow with the number of seconds inside.
export function JumpIcon({ seconds, back, size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <path
        d={back ? 'M12 4a8 8 0 1 1-7.4 5' : 'M12 4a8 8 0 1 0 7.4 5'}
        fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"
      />
      <path d={back ? 'M12 1.5 8.5 4 12 6.5z' : 'M12 1.5 15.5 4 12 6.5z'} fill="currentColor" />
      <text x="12" y="15.5" textAnchor="middle" fontSize="7.5" fontWeight="600" fill="currentColor">{seconds}</text>
    </svg>
  );
}

export function IconButton({ label, onClick, children, className = '', disabled = false }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick} disabled={disabled}
      className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-full p-2 text-zinc-200 hover:bg-zinc-800 hover:text-white disabled:opacity-40 ${className}`}>
      {children}
    </button>
  );
}

export function PlayPauseButton({ playing, onClick, size = 28, className = '' }) {
  return (
    <button type="button" aria-label={playing ? 'Pause' : 'Play'} onClick={onClick}
      className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-full bg-sky-500 text-zinc-950 hover:bg-sky-400 ${className}`}>
      {playing ? <PauseIcon size={size} /> : <PlayIcon size={size} />}
    </button>
  );
}

// 1.0×, 1.25×
export function formatSpeed(speed) {
  return `${Number.isInteger(Math.round(speed * 100) / 10) ? speed.toFixed(1) : speed.toFixed(2)}×`;
}
