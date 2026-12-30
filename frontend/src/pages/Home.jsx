import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import { dateLocale, t } from '../i18n.js';
import BookCard from '../components/BookCard.jsx';
import ScrollRow from '../components/ScrollRow.jsx';
import { SeriesCard } from './Comics.jsx';
import { Loading, Problem } from '../components/States.jsx';

// A row of books with its label: Home's shelves, and the book page's "More by" rows.
// `level`: its heading's level, one below the heading it sits under.
export function Shelf({ shelf, level = 2 }) {
  const Heading = `h${level}`;
  return (
    <section className="space-y-2">
      <Heading className="font-medium">{shelf.label}</Heading>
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
      <h2 className="font-medium">{t('Continue reading comics')}</h2>
      <ScrollRow label={t('Continue reading comics')}>
        {items.map((c) => (
          <div key={c.series_id} className="w-24 shrink-0 sm:w-28 xl:w-32">
            <SeriesCard series={{ id: c.series_id, name: c.series_name, cover: c.cover }}
              note={t('{chapter} · page {page} of {pages}', { chapter: c.chapter_title, page: c.page + 1, pages: c.pages })} />
          </div>
        ))}
      </ScrollRow>
    </section>
  );
}

// Magazines from Kavita (a library named "Magazines"), the one with the
// newest issue first. Hidden when there are none.
function MagazinesShelf() {
  const [data, setData] = useState(null);
  useEffect(() => {
    let live = true;
    api('/comics/magazines?size=20')
      .then((r) => live && setData(r))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  if (!data || !data.latest.length) return null;
  const lib = data.libraries[0];
  return (
    <section className="space-y-2">
      <div className="flex items-baseline gap-3">
        <h2 className="font-medium">{t('Magazines')}</h2>
        {lib && <Link to={`/comics/${lib.id}`} className="text-sm text-sky-400 hover:underline">{t('See all')}</Link>}
      </div>
      <ScrollRow label={t('Magazines')}>
        {data.latest.map((m) => (
          <div key={m.id} className="w-24 shrink-0 sm:w-28 xl:w-32">
            <SeriesCard series={m} note={m.issue_at ? t('New issue {day}', { day: shortDay(m.issue_at) }) : null} />
          </div>
        ))}
      </ScrollRow>
    </section>
  );
}

const shortDay = (ms) => new Date(ms).toLocaleDateString(dateLocale(), { month: 'short', day: 'numeric' });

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
        if (live) setError(e);
      }
    })();
    return () => {
      live = false;
    };
  }, []);

  const empty = groups && groups.every((g) => g.shelves.length === 0);
  return (
    <div className="space-y-6">
      <h1 className="text-xl font-medium" data-title={t('Home')}>{t('Hi, {name}', { name: user.username })}</h1>
      {error && <Problem error={error} />}
      {!groups && !error && <Loading shape="shelves" />}
      {user.sees_comics && <ComicsShelf />}
      {user.sees_comics && <MagazinesShelf />}
      {empty && <p className="text-sm text-zinc-400">{t('Nothing here yet. Your books show up once Audiobookshelf has them.')}</p>}
      {groups &&
        groups
          .filter((g) => g.shelves.length > 0)
          .map(({ lib, shelves }) => (
            <div key={lib.id} className="space-y-4">
              {groups.length > 1 && <h2 className="text-lg font-semibold text-sky-400">{lib.name}</h2>}
              {shelves.map((s) => (
                <Shelf key={s.id} shelf={s} level={groups.length > 1 ? 3 : 2} />
              ))}
            </div>
          ))}
    </div>
  );
}
