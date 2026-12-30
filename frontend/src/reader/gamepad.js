import { useEffect, useRef } from 'react';

// A game controller's shoulder buttons (a handheld's L and R) turn pages, read
// through the browser's Gamepad API while a controller is connected. The
// d-pad needs nothing here: browsers and Android's web view send it as arrow
// keys. Standard layout: button 4 is the left shoulder, 5 the right.
export const LEFT_SHOULDER = 4;
export const RIGHT_SHOULDER = 5;

// Which shoulder buttons went down since the last look: 'left' and/or 'right'.
// was: the buttons held last time, by pad index; updated in place.
export function newPresses(pads, was) {
  const presses = [];
  for (const pad of pads || []) {
    if (!pad || !pad.buttons) continue;
    const held = [LEFT_SHOULDER, RIGHT_SHOULDER].filter((b) => pad.buttons[b] && pad.buttons[b].pressed);
    const before = was.get(pad.index) || [];
    for (const b of held) if (!before.includes(b)) presses.push(b === LEFT_SHOULDER ? 'left' : 'right');
    was.set(pad.index, held);
  }
  return presses;
}

// Calls onPress('left' | 'right') for each shoulder button press.
export function useShoulderButtons(onPress) {
  const latest = useRef(onPress);
  useEffect(() => {
    latest.current = onPress;
  });
  useEffect(() => {
    const nav = typeof navigator === 'undefined' ? null : navigator;
    if (!nav || typeof nav.getGamepads !== 'function' || typeof window.requestAnimationFrame !== 'function') return undefined;
    const was = new Map();
    let frame = null;
    const anyPad = () => [...(nav.getGamepads() || [])].some(Boolean);
    const look = () => {
      frame = null;
      let pads;
      try {
        pads = [...(nav.getGamepads() || [])];
      } catch {
        return;
      }
      newPresses(pads, was).forEach((side) => latest.current(side));
      if (pads.some(Boolean)) frame = window.requestAnimationFrame(look);
    };
    const start = () => {
      if (frame === null) frame = window.requestAnimationFrame(look);
    };
    window.addEventListener('gamepadconnected', start);
    try {
      if (anyPad()) start();
    } catch {
      // the browser won't say: wait for a controller to connect
    }
    return () => {
      window.removeEventListener('gamepadconnected', start);
      if (frame !== null) window.cancelAnimationFrame(frame);
    };
  }, []);
}
