import { useEffect, useState } from 'react';
import { api } from '../api.js';
import BookCard from '../components/BookCard.jsx';
import ScrollRow from '../components/ScrollRow.jsx';
import { SeriesCard } from './Comics.jsx';

// A row of books with its label: Home's shelves, and the book page's "More by" rows.
export function Shelf({ shelf }) {
  return (
    <section className="space-y-2">
      <h3 className="font-medium">{shelf.label}</h3>
      <ScrollRow label={shelf.label}>
        {shelf.items.map((b) => (
          <div key={b.id} className="w-28 shrink-0 sm:w-32 xl:w-36">
            <BookCard book={b} />
          </div>
        ))}
      </ScrollRow>
    </section>
  );
}

// Comics someone is partway through. Hidden when there are none, or when
// Kavita can't be reached: the books still show.
function ComicsShelf() {
  const [items, setItems] = useState([]);
  useEffect(() => {
    let live = true;
    api('/comics/continue')
      .then((r) => live && setItems(r))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  if (!items.length) return null;
  return (
    <section className="space-y-2">
      <h3 className="font-medium">Continue reading comics</h3>
      <ScrollRow label="Continue reading comics">
        {items.map((c) => (
          <div key={c.series_id} className="w-24 shrink-0 sm:w-28 xl:w-32">
            <SeriesCard series={{ id: c.series_id, name: c.series_name, cover: c.cover }}
              note={`${c.chapter_title} · page ${c.page + 1} of ${c.pages}`} />
          </div>
        ))}
      </ScrollRow>
    </section>
  );
}

export default function Home({ user }) {
  const [groups, setGroups] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const libs = await api('/libraries');
        const loaded = await Promise.all(
          libs.map(async (lib) => ({ lib, shelves: await api(`/libraries/${lib.id}/shelves`) })),
        );
        if (live) setGroups(loaded);
      } catch (e) {
        if (live) setError(e.message);
      }
    })();
    return () => {
      live = false;
    };
  }, []);

  const empty = groups && groups.every((g) => g.shelves.length === 0);
  return (
    <div className="space-y-6">
      <h2 className="text-xl font-medium">Hi, {user.username}</h2>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {!groups && !error && <p className="text-sm text-zinc-400">Loading…</p>}
      {user.sees_comics && <ComicsShelf />}
      {empty && <p className="text-sm text-zinc-400">Nothing here yet. Your books show up once Audiobookshelf has them.</p>}
      {groups &&
        groups
          .filter((g) => g.shelves.length > 0)
          .map(({ lib, shelves }) => (
            <div key={lib.id} className="space-y-4">
              {groups.length > 1 && <h2 className="text-lg font-semibold text-sky-400">{lib.name}</h2>}
              {shelves.map((s) => (
                <Shelf key={s.id} shelf={s} />
              ))}
            </div>
          ))}
    </div>
  );
}
