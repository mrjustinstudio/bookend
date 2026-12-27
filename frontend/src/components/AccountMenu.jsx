import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router';

export function initial(name) {
  const first = String(name || '').trim().charAt(0);
  return first ? first.toUpperCase() : '?';
}

export function Badge({ name, big = false }) {
  return (
    <span aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center rounded-full bg-sky-600 font-bold text-white ${
        big ? 'h-11 w-11 text-xl' : 'h-8 w-8 text-sm'
      }`}>
      {initial(name)}
    </span>
  );
}

const ITEM = 'flex min-h-11 w-full items-center rounded-md px-3 text-left text-sm text-zinc-200 hover:bg-zinc-800 hover:text-white';

// The round badge with the person's initial at the top right, as in the
// phone app. It opens: who's signed in, My account, Your devices, Link a TV
// and Sign out. It closes on Esc, a click outside, a link or a new page.
export default function AccountMenu({ user, onSignOut }) {
  // Open only on the page it was opened on, so going anywhere closes it.
  const { pathname, hash } = useLocation();
  const here = `${pathname}${hash}`;
  const [openOn, setOpenOn] = useState(null);
  const open = openOn === here;
  const box = useRef(null);
  const button = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => box.current && !box.current.contains(e.target) && setOpenOn(null);
    const onKey = (e) => {
      if (e.key !== 'Escape') return;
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

  const name = user.username || '';
  return (
    <div ref={box} className="relative">
      <button ref={button} type="button" onClick={() => setOpenOn(open ? null : here)}
        className="inline-flex h-11 w-11 items-center justify-center rounded-full hover:bg-zinc-800"
        aria-label={name ? `Account: ${name}` : 'Account'} aria-expanded={open} aria-controls="account-menu">
        <Badge name={name} />
      </button>
      {open && (
        <div id="account-menu" role="group" aria-label="Account"
          className="absolute right-0 top-full z-50 mt-2 w-64 rounded-lg border border-zinc-800 bg-zinc-950 p-2 shadow-2xl">
          <div className="flex items-center gap-3 px-2 pb-2 pt-1">
            <Badge name={name} big />
            <div className="min-w-0">
              <p className="truncate font-medium" title={name}>{name}</p>
              <p className="text-xs text-zinc-500">Signed in</p>
            </div>
          </div>
          <div className="border-t border-zinc-800 pt-1">
            <Link className={ITEM} to="/account" onClick={() => setOpenOn(null)}>My account</Link>
            <Link className={ITEM} to="/account#devices" onClick={() => setOpenOn(null)}>Your devices</Link>
            <Link className={ITEM} to="/link-tv" onClick={() => setOpenOn(null)}>Link a TV</Link>
            <button type="button" className={ITEM} onClick={onSignOut}>Sign out</button>
          </div>
        </div>
      )}
    </div>
  );
}
