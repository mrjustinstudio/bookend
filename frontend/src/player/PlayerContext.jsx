import { createContext, useContext, useEffect, useRef, useSyncExternalStore } from 'react';
import { PlayerEngine } from './engine.js';
import { openChannel, PlayerLink } from './link.js';

const PlayerContext = createContext(null);
const LinkContext = createContext(null);

// One player for the whole app, so a book keeps playing while you browse.
// `mini` is the pop-out player window. Tests pass their own `engine` and
// `link`.
export function PlayerProvider({ engine, link, mini = false, children }) {
  const ref = useRef(engine || null);
  if (!ref.current) {
    const audio = document.createElement('audio');
    audio.preload = 'auto';
    ref.current = new PlayerEngine({ audio });
  }
  const player = ref.current;

  const linkRef = useRef(link || null);
  if (!linkRef.current) linkRef.current = new PlayerLink({ player, mini });
  const playerLink = linkRef.current;

  // Talk to Bookend's other windows while this one is open. A link passed in
  // by a test brings its own channel.
  useEffect(() => {
    if (!link) playerLink.channel = openChannel();
    playerLink.start();
    return () => playerLink.stop();
  }, [playerLink, link]);

  useEffect(() => {
    player.loadSettings();
  }, [player]);

  useEffect(() => {
    if (typeof window === 'undefined') return undefined;
    const leave = () => {
      player.leave();
      playerLink.leave();
    };
    const hidden = () => {
      if (document.visibilityState === 'hidden' && !player.getState().playing) player.save();
    };
    window.addEventListener('pagehide', leave);
    document.addEventListener('visibilitychange', hidden);
    return () => {
      window.removeEventListener('pagehide', leave);
      document.removeEventListener('visibilitychange', hidden);
    };
  }, [player, playerLink]);

  return (
    <PlayerContext.Provider value={player}>
      <LinkContext.Provider value={playerLink}>{children}</LinkContext.Provider>
    </PlayerContext.Provider>
  );
}

// The player and its state; the screen redraws as the state changes.
export function usePlayer() {
  const player = useContext(PlayerContext);
  const state = useSyncExternalStore(player.subscribe, player.getState, player.getState);
  return [state, player];
}

// What another Bookend window is playing (null when none), and the link to
// send it commands or pop this player out.
export function usePlayerLink() {
  const link = useContext(LinkContext);
  const remote = useSyncExternalStore(link.subscribe, link.getRemote, link.getRemote);
  return [remote, link];
}
