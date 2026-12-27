import { useCallback, useEffect, useRef, useState } from 'react';

// How every search shows it's working, the same in all of our apps. Pressing
// Search always takes the old answer away at once (the results, "Nothing
// found" or an error), so nobody wonders which search it belongs to. The button
// gets a spinner and "Searching…", a line says what is being searched for, and
// the results area fills with pulsing placeholders shaped like the results.
// With reduced motion on, nothing moves and the words stay.

export const SLOW_MS = 8000;
export const SLOW_LINE = 'Still looking. Some searches take a little longer.';
// The spinner stays at least this long, so even an instant answer is seen to be new.
export const LEAST_MS = 400;

// What a search by title and author is called in its messages.
export const bookWords = (title, author) => (author ? `${title} by ${author}` : title);

// Runs searches so that only the newest one's answer is used. Gives back:
//   turn: 0 when nothing is being looked for, else the search's number.
//   words: what the newest search is (or was) for, for its messages.
//   run({ words, key, least }, look, show, fail): the caller clears its old
//     answer first. Asking for the same `key` (the words, unless given) while
//     it's on its way doesn't ask twice. `least: 0` is for searches nobody
//     pressed a button for. Gives back the answer, or null when it failed or a
//     newer search took over.
//   stop(): forget the search under way.
export function useSearching() {
  const [now, setNow] = useState({ turn: 0, words: '' });
  const latest = useRef({ n: 0, key: null, answer: null });

  const run = useCallback(({ words = '', key = words, least = LEAST_MS }, look, show, fail) => {
    if (latest.current.key === key) return latest.current.answer;
    const mine = { n: latest.current.n + 1, key, answer: null };
    latest.current = mine;
    setNow({ turn: mine.n, words });
    mine.answer = (async () => {
      const seen = least ? new Promise((done) => setTimeout(done, least)) : null;
      let r = null;
      let problem = null;
      try {
        r = await look();
      } catch (e) {
        problem = e;
      }
      await seen;
      if (latest.current.n !== mine.n) return null;
      latest.current = { n: mine.n, key: null, answer: null };
      setNow({ turn: 0, words });
      if (problem) fail(problem.message);
      else show(r);
      return r;
    })();
    return mine.answer;
  }, []);

  const stop = useCallback(() => {
    latest.current = { n: latest.current.n + 1, key: null, answer: null };
    setNow((s) => ({ ...s, turn: 0 }));
  }, []);

  return { turn: now.turn, words: now.words, searching: now.turn > 0, run, stop };
}

export function Spinner() {
  return (
    <span aria-hidden="true" data-testid="spinner"
      className="h-4 w-4 shrink-0 rounded-full border-2 border-current border-t-transparent motion-safe:animate-spin" />
  );
}

// A search's button. It stays pressable while searching, so other words can be
// looked for without waiting.
export function SearchButton({ searching, className = 'btn', type = 'submit', children = 'Search', ...rest }) {
  return (
    <button {...rest} type={type} className={`${className} gap-2`}>
      {searching ? <><Spinner />Searching…</> : children}
    </button>
  );
}

// Says what is being searched for, and once it has taken a while that it's
// still looking. It's always on the page (empty), because screen readers only
// announce changes to it.
export function SearchingNote({ search: { turn, words } }) {
  const [slowTurn, setSlowTurn] = useState(0);
  useEffect(() => {
    if (!turn) return undefined;
    const timer = setTimeout(() => setSlowTurn(turn), SLOW_MS);
    return () => clearTimeout(timer);
  }, [turn]);
  const on = turn > 0;
  return (
    <div aria-live="polite" className={on ? 'text-sm break-words text-zinc-400' : 'sr-only'}>
      {on && <p>{words ? `Searching for “${words}”` : 'Searching…'}</p>}
      {on && slowTurn === turn && <p>{SLOW_LINE}</p>}
    </div>
  );
}

// "Nothing found", naming the search it belongs to. `children`: what to try.
export function NothingFound({ words, children }) {
  return (
    <p className="text-sm break-words text-zinc-400">
      {`Nothing found for “${words}”.`}{children && ' '}{children}
    </p>
  );
}

const Box = ({ className }) => <div className={`rounded-md bg-zinc-800 ${className}`} />;
const Words = ({ className }) => <div className={`h-3 rounded-sm bg-zinc-800 ${className}`} />;

function Card({ cover }) {
  return (
    <div className="space-y-2">
      <Box className={`w-full ${cover}`} />
      <Words className="w-4/5" />
      <Words className="w-1/2" />
    </div>
  );
}

// Each shape matches what it stands in for.
const SHAPES = {
  // Books (BookGrid) and comics (SeriesGrid).
  books: { count: 12, box: 'cover-grid', One: () => <Card cover="aspect-square" /> },
  comics: { count: 12, box: 'cover-grid', One: () => <Card cover="aspect-[2/3]" /> },
  // Cover pictures to pick from, each with where it's from.
  pictures: {
    count: 8,
    box: 'grid grid-cols-[repeat(auto-fill,minmax(7rem,1fr))] gap-3',
    One: () => <div className="space-y-2"><Box className="aspect-square w-full" /><Words className="w-2/3" /></div>,
  },
  // Audible's matches: a small cover and a few lines beside it.
  matches: {
    count: 3,
    box: 'space-y-2',
    One: () => (
      <div className="flex items-start gap-3 rounded-md border border-zinc-800 p-2">
        <Box className="h-16 w-16 shrink-0" />
        <div className="flex-1 space-y-2 py-1">
          <Words className="w-2/3" />
          <Words className="w-1/2" />
          <Words className="w-1/3" />
        </div>
      </div>
    ),
  },
  // A list of lines, like chapters with their times.
  lines: {
    count: 6,
    box: 'rounded-sm border border-zinc-800',
    One: () => (
      <div className="flex justify-between gap-4 border-b border-zinc-800 px-3 py-2 last:border-0">
        <Words className="w-1/2" />
        <Words className="w-12" />
      </div>
    ),
  },
};

export function Placeholders({ shape = 'books', count }) {
  const { box, One, count: usual } = SHAPES[shape];
  return (
    <div aria-hidden="true" data-testid="placeholders" className={`${box} motion-safe:animate-pulse`}>
      {Array.from({ length: count || usual }, (_, i) => <One key={i} />)}
    </div>
  );
}

// The results area: placeholders while a search is on its way, then whatever
// is inside (the results, "Nothing found" or an error).
export default function SearchArea({ search, shape, count, children }) {
  return (
    <>
      <SearchingNote search={search} />
      {search.searching ? <Placeholders shape={shape} count={count} /> : children}
    </>
  );
}
