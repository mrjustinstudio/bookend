import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { dialogOpen } from './Confirm.jsx';
import { MoreIcon } from './icons.jsx';
import { t } from '../i18n.js';

// The "…" button at the end of a title page's row of actions (DESIGN-RULES
// C5): the main action and up to three quiet buttons stay in the row, and
// everything else is in here. It opens a menu that closes on Esc (focus goes
// back to the button), a click outside, a choice or a new page; the arrow
// keys, Home and End move between its items.
//
// items: { label, icon, onSelect } for an action, { label, icon, to } for a
// page, { heading } to start a group (like "Admin"). Falsy entries are left
// out, so a page can write `isAdmin && {...}`.

const ENTRY = '[role="menuitem"]:not([disabled])';
const WIDTH = 240; // px
const EDGE = 8; // px kept clear of the window's edges
const ITEM = 'flex min-h-11 w-full items-center gap-2 rounded-sm px-3 text-left text-sm text-zinc-200 hover:bg-zinc-800 hover:text-zinc-50 focus:bg-zinc-800 focus:outline-none disabled:opacity-50';

export default function MoreMenu({ label = t('More actions'), items, id = 'more-menu' }) {
  // Open only on the page it was opened on, so going anywhere closes it.
  const { pathname, hash } = useLocation();
  const here = `${pathname}${hash}`;
  const [openOn, setOpenOn] = useState(null);
  const [place, setPlace] = useState({ left: 0, width: WIDTH });
  const open = openOn === here;
  const box = useRef(null);
  const button = useRef(null);
  const menu = useRef(null);
  const shown = items.filter(Boolean);

  useEffect(() => {
    if (!open) return undefined;
    const first = menu.current && menu.current.querySelector(ENTRY);
    if (first) first.focus();
    const onDown = (e) => box.current && !box.current.contains(e.target) && !dialogOpen() && setOpenOn(null);
    const onKey = (e) => {
      if (e.key !== 'Escape' || dialogOpen()) return;
      setOpenOn(null);
      if (button.current) button.current.focus();
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const move = (e) => {
    // Tab leaves the menu, as it does any menu, so it closes.
    if (e.key === 'Tab') {
      setOpenOn(null);
      return;
    }
    const all = [...e.currentTarget.querySelectorAll(ENTRY)];
    if (!all.length) return;
    const at = all.indexOf(document.activeElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    all[(to + all.length) % all.length].focus();
  };

  // The menu opens under the button with their right edges lined up, moved
  // back on screen when that would go past an edge (a "…" in the middle of a
  // phone's screen), and narrower on a very small one.
  const toggle = () => {
    if (open) {
      setOpenOn(null);
      return;
    }
    const r = button.current.getBoundingClientRect();
    const room = window.innerWidth;
    const width = Math.min(WIDTH, room - 2 * EDGE);
    const left = Math.min(Math.max(r.right - width, EDGE), room - EDGE - width);
    setPlace({ left: left - r.left, width });
    setOpenOn(here);
  };

  // Focus goes back to the "…" button, as after any menu; what the choice
  // opens sits just after the row.
  const choose = (item) => {
    setOpenOn(null);
    if (button.current) button.current.focus();
    if (item.onSelect) item.onSelect();
  };

  if (!shown.some((i) => !i.heading)) return null;
  return (
    <div ref={box} className="relative">
      <button ref={button} type="button" className="btn-quiet w-11 px-0" aria-label={label}
        aria-haspopup="menu" aria-expanded={open} aria-controls={open ? id : undefined}
        onClick={toggle}>
        <MoreIcon />
      </button>
      {open && (
        <div ref={menu} id={id} role="menu" aria-label={label} onKeyDown={move}
          style={place} className="absolute z-20 mt-1 grid gap-0.5 rounded-md border border-zinc-700 bg-zinc-900 p-1 shadow-lg light:bg-zinc-950">
          {shown.map((item, i) => {
            if (item.heading) {
              return (
                <p key={`h-${item.heading}`} role="presentation"
                  className={`px-3 pb-1 text-[11px] font-semibold tracking-wider text-zinc-500 uppercase ${i > 0 ? 'mt-1 border-t border-zinc-800 pt-2' : 'pt-1'}`}>
                  {item.heading}
                </p>
              );
            }
            const inside = <>{item.icon}{item.label}</>;
            return item.to ? (
              <Link key={item.label} role="menuitem" className={ITEM} to={item.to} onClick={() => setOpenOn(null)}>{inside}</Link>
            ) : (
              <button key={item.label} type="button" role="menuitem" className={ITEM} disabled={item.disabled}
                onClick={() => choose(item)}>
                {inside}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
