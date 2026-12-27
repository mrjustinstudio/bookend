import { useCallback, useEffect, useRef, useState } from 'react';
import { inApp, tellApp } from '../inApp.js';

// How long the "tap the middle" hint shows after going full screen.
export const HINT_MS = 3500;

/**
 * The readers' bars, and full screen when they're hidden.
 * - setBars(false): the page fills the screen. In a browser that can, the
 *   browser goes full screen too (not on iPhones, whose Safari can't); in the
 *   phone apps, the app hides its own bar and the clock bar.
 * - setBars(true), Esc, or leaving the browser's full screen: bars back.
 * A hint says how to get them back, for a few seconds.
 */
export function useBars() {
  const [bars, setBarsNow] = useState(true);
  const [hint, setHint] = useState(false);
  const hintTimer = useRef(null);
  const barsRef = useRef(true);

  const setBars = useCallback((on) => {
    setBarsNow(on);
    if (hintTimer.current) clearTimeout(hintTimer.current);
    setHint(!on);
    if (!on) hintTimer.current = setTimeout(() => setHint(false), HINT_MS);
    // Asked for from a tap or a click, as browsers want.
    try {
      if (!on && !inApp() && document.fullscreenEnabled && !document.fullscreenElement) {
        document.documentElement.requestFullscreen().catch(() => {});
      } else if (on && document.fullscreenElement) {
        document.exitFullscreen().catch(() => {});
      }
    } catch {
      // no full screen here: the bars still hide
    }
  }, []);

  const toggle = useCallback(() => setBars(!barsRef.current), [setBars]);

  // The phone app hides or shows its own bar with ours.
  useEffect(() => {
    barsRef.current = bars;
    tellApp({ fullScreen: !bars });
  }, [bars]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape' && !barsRef.current) setBars(true);
    };
    // The browser left full screen (its own Esc or gesture): show the bars.
    const onChange = () => {
      if (!document.fullscreenElement && !barsRef.current) setBarsNow(true);
    };
    window.addEventListener('keydown', onKey);
    document.addEventListener('fullscreenchange', onChange);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.removeEventListener('fullscreenchange', onChange);
      if (hintTimer.current) clearTimeout(hintTimer.current);
      // Leaving the reader: the app's bar comes back.
      tellApp({ fullScreen: false });
      try {
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      } catch {
        // nothing to leave
      }
    };
  }, [setBars]);

  return { bars, setBars, toggle, hint };
}
