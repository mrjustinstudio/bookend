// Sizes the pop-out window to exactly what's in it, so it never needs a
// scrollbar. Browsers let a page resize only a window it opened itself as a
// pop-up, so in a tab this does nothing.
//
// `height` is the content's height. `width`, when given, is the inside width
// to use (the layout's own width); after the first fit it's left alone, so
// someone who drags the window wider or narrower keeps that, and only the
// height follows. The window never grows past the screen: if it would,
// it stops at the screen's height and the page scrolls (`capped`).
export function fitWindow(win, height, width = null) {
  const frameWidth = Math.max(0, win.outerWidth - win.innerWidth);
  const frameHeight = Math.max(0, win.outerHeight - win.innerHeight);
  const roomHeight = (win.screen?.availHeight || Infinity) - frameHeight;
  const wantHeight = Math.ceil(height);
  const inside = { width: width ?? win.innerWidth, height: Math.min(wantHeight, roomHeight) };
  const capped = wantHeight > roomHeight;
  const off = Math.abs(win.innerHeight - inside.height) > 1 || Math.abs(win.innerWidth - inside.width) > 1;
  if (off) win.resizeTo(inside.width + frameWidth, inside.height + frameHeight);
  return { resized: off, capped };
}
