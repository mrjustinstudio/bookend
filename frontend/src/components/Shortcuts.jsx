import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useLocation, useNavigate } from 'react-router';
import { t } from '../i18n.js';
import { dialogOpen } from './Confirm.jsx';

// The keys that work all over Bookend (DESIGN-RULES A5.1): / or Ctrl/⌘ K jumps
// to Search, ? lists the keys, and Esc closes what's open. The account menu's
// "Keyboard shortcuts" opens the same list.

export const SHOW_SHORTCUTS = 'bookend:shortcuts';
// The search page's box, which the keys focus.
export const SEARCH_BOX_ID = 'search-words';

const onMac = () => typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '');

// A key pressed while typing is the typing's, not a shortcut.
export function typingIn(target) {
  if (!target) return false;
  if (target.isContentEditable) return true;
  return /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName || '');
}

export function openShortcuts() {
  window.dispatchEvent(new Event(SHOW_SHORTCUTS));
}

// Called while the list is drawn, so its words come in the language in use.
function groups(mac) {
  const ctrl = mac ? '⌘' : t('Ctrl');
  const esc = t('Esc');
  const space = t('Space');
  return [
    {
      title: t('Anywhere'),
      keys: [
        [['/'], t('Search')],
        [[ctrl, 'K'], t('Search, even while typing')],
        [['?'], t('This list')],
        [[esc], t('Close what’s open')],
      ],
    },
    {
      title: t('Listening'),
      keys: [
        [[t('Play/Pause')], t('Play or pause, with the keyboard’s media keys or headphones')],
        [[t('Next'), t('Previous')], t('Skip ahead or back (or a chapter, as Settings says)')],
      ],
    },
    {
      title: t('Reading an ebook'),
      keys: [
        [['←', '→'], t('Turn the page')],
        [[esc], t('Show the bars again')],
      ],
    },
    {
      title: t('Reading a comic'),
      keys: [
        [['←', '→'], t('Turn the page the way the arrow points')],
        [[space, t('Page Down')], t('Next page')],
        [[t('Shift'), space], t('Page before')],
        [[t('Page Up')], t('Page before')],
        [['+', '−'], t('Zoom in or out')],
        [['0'], t('Zoom out all the way')],
        [[ctrl, t('Mouse wheel')], t('Zoom')],
      ],
    },
  ];
}

function Key({ children }) {
  return (
    <kbd className="inline-flex min-w-7 items-center justify-center rounded border border-zinc-700 bg-zinc-900 px-1.5 py-0.5 font-sans text-xs text-zinc-200 light:bg-zinc-950">
      {children}
    </kbd>
  );
}

function ShortcutsDialog({ onClose }) {
  const titleId = useId();
  const box = useRef(null);
  const close = useRef(null);

  useEffect(() => {
    const before = document.activeElement;
    close.current?.focus();
    return () => {
      if (before && typeof before.focus === 'function' && document.contains(before)) before.focus();
    };
  }, []);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (e.key === 'Tab' && box.current) {
        // The list has one button, so Tab stays on it.
        e.preventDefault();
        close.current?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  const mac = onMac();
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" data-confirm=""
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} role="dialog" aria-modal="true" aria-labelledby={titleId}
        className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-lg border border-zinc-800 bg-zinc-950 p-5 shadow-2xl">
        <div className="flex items-start justify-between gap-4">
          <h2 id={titleId} className="text-lg font-semibold">{t('Keyboard shortcuts')}</h2>
          <button ref={close} type="button" className="btn-quiet" onClick={onClose}>{t('Close')}</button>
        </div>
        {groups(mac).map((g) => (
          <section key={g.title} className="mt-4">
            <h3 className="text-sm font-medium text-zinc-400">{g.title}</h3>
            <dl className="mt-1 divide-y divide-zinc-800">
              {g.keys.map(([keys, what]) => (
                <div key={`${g.title}-${what}`} className="flex items-center justify-between gap-4 py-2 text-sm">
                  <dt className="flex shrink-0 items-center gap-1">
                    {keys.map((k) => <Key key={k}>{k}</Key>)}
                  </dt>
                  <dd className="text-right text-zinc-300">{what}</dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
    </div>,
    document.body,
  );
}

// Listens for the keys on every signed-in page, and shows the list.
export default function Shortcuts() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const { pathname } = useLocation();

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(SHOW_SHORTCUTS, show);
    return () => window.removeEventListener(SHOW_SHORTCUTS, show);
  }, []);

  useEffect(() => {
    const toSearch = () => {
      const box = document.getElementById(SEARCH_BOX_ID);
      if (pathname === '/search' && box) box.focus();
      else navigate('/search', { state: { focusSearch: true } });
    };
    const onKey = (e) => {
      if (e.defaultPrevented || e.altKey || open || dialogOpen()) return;
      const command = e.ctrlKey || e.metaKey;
      if (command && !e.shiftKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        toSearch();
        return;
      }
      if (command || typingIn(e.target)) return;
      if (e.key === '/') {
        e.preventDefault();
        toSearch();
      } else if (e.key === '?') {
        e.preventDefault();
        setOpen(true);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, pathname, navigate]);

  return open ? <ShortcutsDialog onClose={() => setOpen(false)} /> : null;
}
