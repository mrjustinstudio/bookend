import { Fragment, useEffect, useLayoutEffect, useRef } from 'react';
import { N, t } from '../i18n.js';

// Settings' cards, the same pattern as Requestarr's: a title with a small
// pill saying how it stands, an Edit button at the top right, one line on
// what it's for, then a darker box listing what's saved. Changing anything
// takes Edit, so nothing changes by a stray tap.

const TONES = {
  good: 'bg-emerald-900/50 text-emerald-300',
  bad: 'bg-red-900/50 text-red-300',
  quiet: 'bg-zinc-800 text-zinc-300',
};

export function Pill({ children, tone = 'good' }) {
  return <span className={`rounded-sm px-2 py-0.5 text-xs ${TONES[tone]}`}>{children}</span>;
}

// Saved keys and passwords never come back to the page; this is all it shows
// of them (shown with t(HIDDEN)).
export const HIDDEN = N('Saved (hidden)');

// The grid the cards sit in: two across on a computer, three on a very wide screen.
export function CardGrid({ children }) {
  const grid = useEvenCards();
  return (
    <div ref={grid} className="grid items-start gap-6 lg:grid-cols-2 min-[112.5rem]:grid-cols-3">
      {children}
    </div>
  );
}

export function Card({ labelledBy, id, children }) {
  return (
    <section id={id} className="card flex flex-col gap-3 scroll-mt-4" aria-labelledby={labelledBy}>
      {children}
    </section>
  );
}

// A card's title row: the name, its pill, the Edit button while it shows what's
// saved, and the line on what it's for.
export function CardHead({ id, title, pill, tone, onEdit, children }) {
  return (
    <div className="lg:min-h-(--card-head)">
      <div data-card-head className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          {/* The pill sits beside the heading, so the card's name stays its title. */}
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h2 id={id} className="text-lg font-medium">{title}</h2>
            {pill && <Pill tone={tone}>{pill}</Pill>}
          </div>
          {children && <p className="mt-1 text-sm text-zinc-400">{children}</p>}
        </div>
        {onEdit && (
          <button type="button" className="btn-quiet shrink-0" aria-label={t('Edit {title}', { title })} onClick={onEdit}>
            {t('Edit')}
          </button>
        )}
      </div>
    </div>
  );
}

// What's under the title row. In a CardGrid every card has the same room for it.
export function CardBody({ children }) {
  return <div className="flex flex-1 flex-col gap-3 lg:min-h-(--card-body)">{children}</div>;
}

// What's saved, read-only: [label, value] rows (a false row is left out).
export function SavedList({ rows, label }) {
  return (
    <div className="flex-1 rounded-md bg-zinc-950/60 light:bg-zinc-900">
      <dl data-card-body aria-label={label} className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 p-3 text-sm">
        {rows.filter(Boolean).map(([name, value]) => (
          <Fragment key={name}>
            <dt className="text-zinc-400">{name}</dt>
            <dd className="break-words">{value}</dd>
          </Fragment>
        ))}
      </dl>
    </div>
  );
}

// A ref for the first field of a card's form: it gets focus when Edit opens the
// form (not when a card that was never saved shows it from the start).
export function useFocusOnEdit(editing) {
  const ref = useRef(null);
  const was = useRef(editing);
  useEffect(() => {
    if (editing && !was.current) ref.current?.focus();
    was.current = editing;
  }, [editing]);
  return ref;
}

// A change in width smaller than this is the page's scroll bar coming or going.
const SCROLL_BAR = 24;

// Cards in a grid that line up: the cards in a row get room for the row's
// longest line on what it's for (--card-head) and longest saved list
// (--card-body), so their boxes start and end at the same height. A row of
// short cards stays short. It's a minimum, so a card opened with Edit grows
// alone. Used from lg up; in one column each card keeps its own height.
// (Requestarr's evenCards.js, measured per row.)
function useEvenCards() {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const grid = ref.current;
    let width = 0;
    let room = new Map();
    const measure = () => {
      // Room is only taken back when the window changes size: the card that set
      // it may just have been opened with Edit, and the others shouldn't jump.
      if (Math.abs(grid.clientWidth - width) > SCROLL_BAR) {
        room = new Map();
        width = grid.clientWidth;
      }
      const rows = new Map();
      for (const card of grid.children) {
        const top = Math.round(card.offsetTop);
        rows.set(top, [...(rows.get(top) || []), card]);
      }
      for (const [top, cards] of rows) {
        const most = room.get(top) || {};
        for (const part of ['card-head', 'card-body']) {
          for (const card of cards) {
            for (const el of card.querySelectorAll(`[data-${part}]`)) {
              most[part] = Math.max(most[part] || 0, Math.ceil(el.getBoundingClientRect().height));
            }
          }
          if (most[part]) cards.forEach((card) => card.style.setProperty(`--${part}`, `${most[part]}px`));
        }
        room.set(top, most);
      }
    };
    measure();
    const changes = new MutationObserver(measure);
    changes.observe(grid, { childList: true, characterData: true, subtree: true });
    const sizes = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    sizes?.observe(grid);
    return () => {
      changes.disconnect();
      sizes?.disconnect();
    };
  }, []);
  return ref;
}
