import { Link, useLocation } from 'react-router';
import { Cover } from '../components/BookCard.jsx';
import { POPUP_BLOCKED, whereLabel } from './link.js';
import { usePlayer, usePlayerLink } from './PlayerContext.jsx';
import { IconButton, JumpIcon, PlayPauseButton, PopOutIcon } from './controls.jsx';
import { chapterIndexAt } from './timeline.js';

function Bar({ done, children, below }) {
  return (
    <div id="player-bar"
      className="fixed inset-x-0 bottom-0 z-20 border-t border-zinc-800 bg-zinc-900/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-sm md:left-[var(--sidebar-w)]"
      role="region" aria-label="Player">
      <div className="h-0.5 bg-zinc-800" aria-hidden="true">
        <div className="h-full bg-sky-500" style={{ width: `${Math.round(done * 100)}%` }} />
      </div>
      <div className="flex items-center gap-2 px-4 py-2 md:px-6 lg:px-8">{children}</div>
      {below}
    </div>
  );
}

// A book playing in another window: the bar shows it and reaches it.
function ElsewhereBar({ remote, link, settings }) {
  const where = whereLabel(remote);
  return (
    <Bar done={remote.duration ? Math.min(1, remote.time / remote.duration) : 0}>
      <Link to="/player" className="flex min-w-0 flex-1 items-center gap-3" aria-label={`${remote.title}: ${where}`}>
        <div className="w-11 shrink-0"><Cover src={remote.cover} title="" width={120} /></div>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium">{remote.title}</p>
          <p className="truncate text-xs text-sky-400">{where}</p>
        </div>
      </Link>
      <IconButton label={`Rewind ${settings.rewindSeconds} seconds`} onClick={() => link.command('rewind')}
        className="hidden sm:inline-flex">
        <JumpIcon back seconds={settings.rewindSeconds} size={26} />
      </IconButton>
      <PlayPauseButton playing={remote.playing} onClick={() => link.command('toggle')} size={24} className="p-2" />
      <IconButton label={`Skip forward ${settings.forwardSeconds} seconds`} onClick={() => link.command('forward')}
        className="hidden sm:inline-flex">
        <JumpIcon seconds={settings.forwardSeconds} size={26} />
      </IconButton>
      <button type="button" className="btn-quiet shrink-0" onClick={() => link.command('hand-back')}>Play here</button>
    </Bar>
  );
}

// The small player at the bottom of every screen while a book is loaded.
export default function PlayerBar() {
  const [state, player] = usePlayer();
  const [remote, link] = usePlayerLink();
  const { pathname } = useLocation();
  const { session } = state;
  if (pathname === '/player') return null;
  if (!session) return remote ? <ElsewhereBar remote={remote} link={link} settings={player.settings} /> : null;

  const chapter = session.chapters[chapterIndexAt(session.chapters, state.time)];
  const length = chapter ? chapter.end - chapter.start : 0;
  const done = length ? Math.min(1, (state.time - chapter.start) / length) : 0;
  const { rewindSeconds, forwardSeconds } = player.settings;
  const blocked = state.note === POPUP_BLOCKED && (
    <p role="status" className="px-4 pb-2 text-xs text-amber-400 md:px-6 lg:px-8">
      {POPUP_BLOCKED}{' '}
      <button type="button" className="underline" onClick={() => player.clearNote()}>OK</button>
    </p>
  );
  return (
    <Bar done={done} below={blocked}>
      <Link to="/player" className="flex min-w-0 flex-1 items-center gap-3" aria-label={`Open the player: ${session.title}`}>
        <div className="w-11 shrink-0"><Cover src={session.cover} title="" width={120} /></div>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium">{session.title}</p>
          <p className="truncate text-xs text-zinc-400">{chapter ? chapter.title : session.author}</p>
        </div>
      </Link>
      <IconButton label={`Rewind ${rewindSeconds} seconds`} onClick={() => player.rewind()}>
        <JumpIcon back seconds={rewindSeconds} size={26} />
      </IconButton>
      <PlayPauseButton playing={state.playing} onClick={() => player.toggle()} size={24} className="p-2" />
      <IconButton label={`Skip forward ${forwardSeconds} seconds`} onClick={() => player.forward()}>
        <JumpIcon seconds={forwardSeconds} size={26} />
      </IconButton>
      {/* Phones open a "window" as another tab, so there it isn't offered. */}
      <IconButton label="Pop out the player" onClick={() => link.popOut()} className="hidden md:inline-flex">
        <PopOutIcon />
      </IconButton>
    </Bar>
  );
}
