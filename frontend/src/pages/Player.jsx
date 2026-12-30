import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { Cover } from '../components/BookCard.jsx';
import { formatClock, formatDuration } from '../format.js';
import { saveLayout, whereLabel } from '../player/link.js';
import { usePlayer, usePlayerLink } from '../player/PlayerContext.jsx';
import { AudioBookmarks } from '../components/Bookmarks.jsx';
import {
  formatSpeed,
  IconButton,
  JumpIcon,
  LayoutIcon,
  NextChapterIcon,
  PlayPauseButton,
  PopOutIcon,
  PreviousChapterIcon,
} from '../player/controls.jsx';
import { chapterIndexAt } from '../player/timeline.js';
import { CloseIcon } from '../components/icons.jsx';
import { t, tp } from '../i18n.js';

const DOUBLE_TAP_MS = 350;

// Books have chapters; music (an album or a list of songs) has songs.
function unit(session) {
  return session && session.music ? 'song' : 'chapter';
}

// What "left in the …" counts down: the book, the episode or the list.
function leftInWhole(session, time) {
  if (session.music) return t('{time} left in the list', { time });
  return session.podcast ? t('{time} left in the episode', { time }) : t('{time} left in the book', { time });
}

// Where the player's title leads: the book's page, the podcast's, or the
// album's or playlist's (music:album:<id>, music:playlist:<id>).
function aboutLink(session) {
  if (session.podcast) return `/podcasts/show/${session.item_id}`;
  if (!session.music) return `/book/${session.item_id}`;
  const [, kind, id] = session.item_id.split(':');
  return kind === 'album' || kind === 'playlist' ? `/music/${kind}/${id}` : null;
}

// The cover: a quick double tap on the right skips forward, on the left
// rewinds. The page itself never zooms on a double tap (touch-action).
function TapCover({ session, player, className = 'mx-auto w-full max-w-[min(20rem,40dvh)]' }) {
  const last = useRef({ at: 0, side: null });
  const [flash, setFlash] = useState(null);

  useEffect(() => {
    if (!flash) return undefined;
    const id = setTimeout(() => setFlash(null), 700);
    return () => clearTimeout(id);
  }, [flash]);

  const onTap = (e) => {
    const box = e.currentTarget.getBoundingClientRect();
    const side = box.width && e.clientX - box.left < box.width / 2 ? 'back' : 'forward';
    const now = Date.now();
    const second = last.current.side === side && now - last.current.at < DOUBLE_TAP_MS;
    last.current = second ? { at: 0, side: null } : { at: now, side };
    if (!second) return;
    const { doubleTapBackSeconds: back, doubleTapForwardSeconds: ahead } = player.settings;
    if (side === 'back' && back) {
      player.rewind(back);
      setFlash({ side, text: t('−{seconds} s', { seconds: back }) });
    } else if (side === 'forward' && ahead) {
      player.forward(ahead);
      setFlash({ side, text: t('+{seconds} s', { seconds: ahead }) });
    }
  };

  return (
    <div className={`relative cursor-pointer select-none ${className}`} onClick={onTap}
      data-testid="tap-cover" title={t('Double-tap the right side to skip forward, the left side to rewind')}>
      <Cover src={session.cover} title={session.title} width={800} />
      {flash && (
        <div aria-live="polite"
          className={`absolute inset-y-0 flex w-1/2 items-center justify-center rounded-md bg-black/50 text-2xl font-semibold text-white ${flash.side === 'back' ? 'left-0' : 'right-0'}`}>
          {flash.text}
        </div>
      )}
    </div>
  );
}

function Speed({ state, player }) {
  return (
    <div className="flex items-center rounded-md border border-zinc-700">
      <button type="button" className="min-h-11 min-w-11 px-3 text-lg leading-none hover:bg-zinc-800" aria-label={t('Slower')}
        onClick={() => player.slower()}>−</button>
      <span className="min-w-14 text-center text-sm" aria-label={t('Speed')}>{formatSpeed(state.speed)}</span>
      <button type="button" className="min-h-11 min-w-11 px-3 text-lg leading-none hover:bg-zinc-800" aria-label={t('Faster')}
        onClick={() => player.faster()}>+</button>
    </div>
  );
}

// `wide`: the short pop-out has no room above the button, so the choices open
// to its left, in rows of four.
function SleepTimer({ state, player, wide = false }) {
  const [open, setOpen] = useState(false);
  const remaining = player.sleepRemaining();
  const add = player.settings.sleepMinutes[0];

  if (state.sleep) {
    return (
      <div className="flex items-center gap-1">
        <button type="button" className="btn-quiet" onClick={() => player.addSleepTime()}
          aria-label={tp(add, 'Sleep timer: {time} left. Tap to add {n} minutes.', 'Sleep timer: {time} left. Tap to add {n} minutes.', { time: formatClock(remaining) })}>
          {t('Sleep in {time}', { time: formatClock(remaining) })} <span className="text-zinc-500">+{add}</span>
        </button>
        <button type="button" className="btn-quiet" onClick={() => player.setSleep(null)}
          aria-label={t('Turn off the sleep timer')}><CloseIcon size={18} /></button>
      </div>
    );
  }
  return (
    <div className="relative">
      <button type="button" className="btn-quiet" aria-expanded={open} onClick={() => setOpen(!open)}>
        {t('Sleep timer')}
      </button>
      {open && (
        <div role="menu"
          className={`absolute z-10 grid gap-1 rounded-md border border-zinc-700 bg-zinc-900 p-2 light:bg-zinc-950 ${wide ? 'bottom-0 right-full mr-2 w-max grid-cols-4' : 'bottom-full right-0 mb-2 w-44'}`}>
          {player.settings.sleepMinutes.map((m) => (
            <button key={m} type="button" role="menuitem" className="min-h-11 rounded-sm px-3 text-left text-sm hover:bg-zinc-800"
              onClick={() => { player.setSleep(m); setOpen(false); }}>
              {t('{minutes} min', { minutes: m })}
            </button>
          ))}
          <button type="button" role="menuitem" className="min-h-11 rounded-sm px-3 text-left text-sm hover:bg-zinc-800"
            onClick={() => { player.setSleep('chapter'); setOpen(false); }}>
            {unit(player.getState().session) === 'song' ? t('End of song') : t('End of chapter')}
          </button>
        </div>
      )}
    </div>
  );
}

// A book playing in another window (the pop-out), with buttons that reach it.
function Elsewhere({ remote, link, settings }) {
  return (
    <div className="mx-auto max-w-md space-y-4 text-center">
      <div className="mx-auto w-40"><Cover src={remote.cover} title={remote.title} width={400} /></div>
      <div>
        <h1 className="text-xl font-semibold">{remote.title}</h1>
        <p className="text-sm text-sky-400">{whereLabel(remote)}</p>
      </div>
      <p className="text-sm text-zinc-400">
        {remote.chapter ? `${remote.chapter} · ` : ''}
        {t('{current} of {total}', { current: formatClock(remote.time), total: formatClock(remote.duration) })}
      </p>
      <div className="flex items-center justify-center gap-3">
        <IconButton label={tp(settings.rewindSeconds, 'Rewind {n} second', 'Rewind {n} seconds')} onClick={() => link.command('rewind')}>
          <JumpIcon back seconds={settings.rewindSeconds} size={34} />
        </IconButton>
        <PlayPauseButton playing={remote.playing} onClick={() => link.command('toggle')} size={36} className="p-4" />
        <IconButton label={tp(settings.forwardSeconds, 'Skip forward {n} second', 'Skip forward {n} seconds')} onClick={() => link.command('forward')}>
          <JumpIcon seconds={settings.forwardSeconds} size={34} />
        </IconButton>
      </div>
      <button type="button" className="btn" onClick={() => link.command('hand-back')}>{t('Play here instead')}</button>
    </div>
  );
}

// The parts both shapes share.
function Transport({ state, player, chapters, index, compact = false }) {
  const { rewindSeconds, forwardSeconds } = player.settings;
  const jump = compact ? 30 : 34;
  const songs = unit(state.session) === 'song';
  return (
    <div className={`flex items-center ${compact ? 'gap-1' : 'justify-center gap-3'}`}>
      <IconButton label={songs ? t('Previous song') : t('Previous chapter')} onClick={() => player.previousChapter()}><PreviousChapterIcon /></IconButton>
      <IconButton label={tp(rewindSeconds, 'Rewind {n} second', 'Rewind {n} seconds')} onClick={() => player.rewind()}>
        <JumpIcon back seconds={rewindSeconds} size={jump} />
      </IconButton>
      <PlayPauseButton playing={state.playing} onClick={() => player.toggle()} size={compact ? 28 : 36}
        className={compact ? 'p-3' : 'p-4'} />
      <IconButton label={tp(forwardSeconds, 'Skip forward {n} second', 'Skip forward {n} seconds')} onClick={() => player.forward()}>
        <JumpIcon seconds={forwardSeconds} size={jump} />
      </IconButton>
      <IconButton label={songs ? t('Next song') : t('Next chapter')} onClick={() => player.nextChapter()} disabled={index + 1 >= chapters.length}>
        <NextChapterIcon />
      </IconButton>
    </div>
  );
}

function Note({ state, player }) {
  if (!state.note && !state.error) return null;
  return (
    <div className="flex items-start justify-between gap-3 rounded-md border border-zinc-800 px-3 py-2 text-sm">
      <p role={state.error ? 'alert' : 'status'} className={state.error ? 'text-red-400' : 'text-zinc-300'}>
        {state.error || state.note}
      </p>
      <button type="button" className="-my-2 min-h-11 shrink-0 px-3 text-zinc-400 hover:text-zinc-50" onClick={() => player.clearNote()}>{t('OK')}</button>
    </div>
  );
}

// In the pop-out the list scrolls inside itself, so opening it grows the
// window by a set amount instead of past the screen.
// `compact`: a slimmer bar for the wide pop-out, still a 44 px target.
function ChapterList({ chapters, index, player, mini, compact = false }) {
  const songs = unit(player.getState().session) === 'song';
  return (
    <details className={compact ? 'rounded-md border border-zinc-800 px-3' : 'card'}>
      <summary className={`cursor-pointer font-medium ${compact ? 'py-2.5' : ''}`}>{songs ? t('Songs ({count})', { count: chapters.length }) : t('Chapters ({count})', { count: chapters.length })}</summary>
      <ol className={`space-y-1 text-sm ${compact ? 'mb-2' : 'mt-3'} ${mini ? 'max-h-64 overflow-y-auto' : ''}`}>
        {chapters.map((c, i) => (
          <li key={`${c.start}-${i}`}>
            <button type="button" onClick={() => player.seekTo(c.start)}
              aria-current={i === index ? 'true' : undefined}
              className={`flex min-h-11 w-full items-center justify-between gap-4 rounded-sm px-2 text-left hover:bg-zinc-800 ${i === index ? 'text-sky-400' : ''}`}>
              <span>{c.title}{songs && c.artist ? <span className="text-zinc-500"> · {c.artist}</span> : null}</span>
              <span className="text-zinc-500">{songs ? formatClock(c.end - c.start) : formatClock(c.start)}</span>
            </button>
          </li>
        ))}
      </ol>
    </details>
  );
}

// The pop-out's button to switch between its tall and wide shapes.
function LayoutSwitch({ layout, onLayout }) {
  if (!onLayout) return null;
  const wide = layout !== 'wide';
  return (
    <IconButton label={wide ? t('Make the player wide') : t('Make the player tall')} onClick={() => onLayout(wide ? 'wide' : 'tall')}>
      <LayoutIcon wide={wide} />
    </IconButton>
  );
}

// The wide, short pop-out: the cover on the left, everything else beside it.
function WidePlayer({ state, player, session, chapters, chapter, index, length, inChapter, onLayout }) {
  return (
    <div className="space-y-3" data-layout="wide">
      <div className="flex gap-4">
        <TapCover session={session} player={player} className="w-32 shrink-0 self-start" />
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-lg font-semibold" title={session.title}>{session.title}</h1>
          <p className="truncate text-sm text-zinc-400">
            {session.author ? `${session.author} · ` : ''}{chapter.title}
            <span className="text-zinc-500"> · {t('{current} of {total}', { current: index + 1, total: chapters.length })}</span>
          </p>
          <input type="range" className="h-11 w-full accent-sky-500" aria-label={unit(session) === 'song' ? t('Place in this song') : t('Place in this chapter')}
            min={0} max={Math.max(1, Math.floor(length))} step={1} value={Math.floor(inChapter)}
            onChange={(e) => player.seekTo(chapter.start + Number(e.target.value))} />
          <div className="flex justify-between gap-2 text-xs text-zinc-400">
            <span>{formatClock(inChapter)}</span>
            <span className="text-zinc-500">{leftInWhole(session, formatDuration((session.duration - state.time) / state.speed))}</span>
            <span>−{formatClock((length - inChapter) / state.speed)}</span>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <Transport state={state} player={player} chapters={chapters} index={index} compact />
            <div className="flex items-center gap-2">
              {!session.music && <Speed state={state} player={player} />}
              <SleepTimer state={state} player={player} wide />
              <LayoutSwitch layout="wide" onLayout={onLayout} />
            </div>
          </div>
        </div>
      </div>
      <Note state={state} player={player} />
      <ChapterList chapters={chapters} index={index} player={player} mini compact />
      {!session.music && !session.podcast && (
        <AudioBookmarks key={session.item_id} itemId={session.item_id} time={state.time} chapterTitle={chapter.title}
          onJump={(at) => player.seekTo(at)} compact />
      )}
    </div>
  );
}

// `mini`: the pop-out window, which has no menu and nothing to pop out.
// `layout` ('tall' or 'wide') and `onLayout` only matter there.
export default function Player({ mini = false, layout = 'tall', onLayout = null }) {
  const [state, player] = usePlayer();
  const [remote, link] = usePlayerLink();
  const { session } = state;

  if (!session) {
    if (!mini && remote && !state.loading) return <Elsewhere remote={remote} link={link} settings={player.settings} />;
    return (
      <div className="space-y-2">
        <h1 className="sr-only">{t('Player')}</h1>
        {state.loading ? <p className="text-zinc-400">{t('Starting…')}</p> : <p>{t('Nothing is playing.')}</p>}
        {state.error && <p role="alert" className="text-sm text-red-400">{state.error}</p>}
        {!state.loading && !mini && <Link className="text-sky-400 hover:underline" to="/library">{t('Pick an audiobook')}</Link>}
        {!state.loading && mini && <p className="text-sm text-zinc-400">{t('You can close this window.')}</p>}
      </div>
    );
  }

  const { chapters } = session;
  const index = chapterIndexAt(chapters, state.time);
  const chapter = chapters[index];
  const length = chapter.end - chapter.start;
  const inChapter = Math.min(length, Math.max(0, state.time - chapter.start));

  if (mini && layout === 'wide') {
    return (
      <WidePlayer state={state} player={player} session={session} chapters={chapters} chapter={chapter}
        index={index} length={length} inChapter={inChapter} onLayout={onLayout} />
    );
  }

  const popOut = (shape) => {
    saveLayout(shape);
    link.popOut(undefined, shape);
  };

  return (
    <div className={`mx-auto max-w-md ${mini ? 'space-y-4' : 'space-y-5'}`} data-layout={mini ? 'tall' : undefined}>
      <TapCover session={session} player={player} className={mini ? 'mx-auto w-48' : undefined} />
      <div className="text-center">
        <h1 className="text-xl font-semibold">{session.title}</h1>
        {mini ? (
          session.author && <p className="text-sm text-zinc-400">{session.author}</p>
        ) : (
          aboutLink(session)
            ? <Link className="text-sm text-zinc-400 hover:text-sky-400" to={aboutLink(session)}>{session.author || (session.music ? t('About this album') : session.podcast ? t('About this podcast') : t('About this book'))}</Link>
            : session.author && <p className="text-sm text-zinc-400">{session.author}</p>
        )}
      </div>

      <div className="space-y-1">
        <p className="text-center text-sm">
          {chapter.title}{session.music && chapter.artist ? ` · ${chapter.artist}` : ''}{' '}
          <span className="text-zinc-500">· {t('{current} of {total}', { current: index + 1, total: chapters.length })}</span>
        </p>
        <input type="range" className="h-11 w-full accent-sky-500" aria-label={unit(session) === 'song' ? t('Place in this song') : t('Place in this chapter')}
          min={0} max={Math.max(1, Math.floor(length))} step={1} value={Math.floor(inChapter)}
          onChange={(e) => player.seekTo(chapter.start + Number(e.target.value))} />
        <div className="flex justify-between text-xs text-zinc-400">
          <span>{formatClock(inChapter)}</span>
          <span>−{formatClock((length - inChapter) / state.speed)}</span>
        </div>
        <p className="text-center text-xs text-zinc-500">
          {leftInWhole(session, formatDuration((session.duration - state.time) / state.speed))}
        </p>
      </div>

      <Transport state={state} player={player} chapters={chapters} index={index} />

      <div className="flex flex-wrap items-center justify-center gap-3">
        {!session.music && <Speed state={state} player={player} />}
        <SleepTimer state={state} player={player} />
        {mini && <LayoutSwitch layout="tall" onLayout={onLayout} />}
        {!mini && !session.music && !session.podcast && (
          <>
            <button type="button" className="btn-quiet hidden gap-2 md:inline-flex" onClick={() => popOut('tall')}
              aria-label={t('Pop out the player')} title={t('Open the player in a small window of its own')}>
              <PopOutIcon size={18} /> {t('Pop out')}
            </button>
            <button type="button" className="btn-quiet hidden gap-2 md:inline-flex" onClick={() => popOut('wide')}
              aria-label={t('Pop out the player, wide')} title={t('Open the player in a wide, short window of its own')}>
              <LayoutIcon wide size={18} /> {t('Wide')}
            </button>
          </>
        )}
      </div>

      <Note state={state} player={player} />
      <ChapterList chapters={chapters} index={index} player={player} mini={mini} />
      {!session.music && !session.podcast && (
        <AudioBookmarks key={session.item_id} itemId={session.item_id} time={state.time} chapterTitle={chapter.title}
          onJump={(at) => player.seekTo(at)} compact={mini} />
      )}
    </div>
  );
}
