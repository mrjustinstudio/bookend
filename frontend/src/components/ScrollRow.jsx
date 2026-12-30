import { useCallback, useEffect, useRef, useState } from 'react';
import { LeftIcon, RightIcon } from './icons.jsx';
import { t } from '../i18n.js';

// A row of covers that scrolls sideways. Its scrollbar is thin and shows
// while the pointer is over the row; on wider screens arrow buttons appear
// too, for a mouse with no sideways scroll.
export default function ScrollRow({ label, children }) {
  const row = useRef(null);
  const [ends, setEnds] = useState({ start: true, end: true });

  const measure = useCallback(() => {
    const el = row.current;
    if (!el) return;
    setEnds({
      start: el.scrollLeft <= 1,
      end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 1,
    });
  }, []);

  useEffect(() => {
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [measure, children]);

  const go = (direction) => {
    const el = row.current;
    if (el) el.scrollBy({ left: direction * Math.max(el.clientWidth * 0.8, 120), behavior: 'smooth' });
  };

  const arrow = 'absolute top-[35%] z-10 hidden h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full ' +
    'border border-zinc-700 bg-zinc-900/90 light:bg-zinc-950/90 text-xl text-zinc-100 shadow-lg hover:bg-zinc-800 ' +
    'md:group-hover:flex md:group-focus-within:flex';

  return (
    <div className="group relative">
      <div ref={row} onScroll={measure} className="shelf-row flex gap-3 overflow-x-auto pb-2">
        {children}
      </div>
      {!ends.start && (
        <button type="button" className={`${arrow} left-1`} aria-label={t('Scroll {name} left', { name: label })} onClick={() => go(-1)}>
          <LeftIcon />
        </button>
      )}
      {!ends.end && (
        <button type="button" className={`${arrow} right-1`} aria-label={t('Scroll {name} right', { name: label })} onClick={() => go(1)}>
          <RightIcon />
        </button>
      )}
    </div>
  );
}
