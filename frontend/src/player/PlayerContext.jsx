import { createContext, useContext, useEffect, useState, useSyncExternalStore } from 'react';
import { PlayerEngine } from './engine.js';
import { openChannel, PlayerLink } from './link.js';

const PlayerContext = createContext(null);
const LinkContext = createContext(null);

// Runs `make` the first time only, however often the result is called. React
// calls a useState starter twice while developing, and a second player would
// take over the lock-screen buttons.
function once(make) {
  let made = false;
  let value;
  return () => {
    if (!made) {
      value = make();
      made = true;
    }
    return value;
  };
}

function newEngine() {
  const audio = document.createElement('audio');
  audio.preload = 'auto';
  return new PlayerEngine({ audio });
}

// The link is a plain object this window keeps (not React state), so it gets
// a fresh channel each time it starts: stopping closes the last one.
function giveChannel(playerLink) {
  playerLink.channel = openChannel();
}

// One player for the whole app, so a book keeps playing while you browse.
// `mini` is the pop-out player window. Tests pass their own `engine` and
// `link`.
export function PlayerProvider({ engine, link, mini = false, children }) {
  const [player] = useState(once(() => engine || newEngine()));
  const [playerLink] = useState(once(() => link || new PlayerLink({ player, mini })));

  // Talk to Bookend's other windows while this one is open. A link passed in
  // by a test brings its own channel.
  useEffect(() => {
    if (!link) giveChannel(playerLink);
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
