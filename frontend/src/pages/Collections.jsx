import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { api } from '../api.js';
import { Cover } from '../components/BookCard.jsx';
import { withWidth } from '../format.js';

// A collection's picture: its first books' covers, four to a square.
export function Mosaic({ covers, cover, name }) {
  if (cover) return <Cover src={cover} title={name} />;
  const four = (covers || []).slice(0, 4);
  if (four.length < 2) return <Cover src={four[0]} title={name} />;
  return (
    <div className="grid aspect-square w-full grid-cols-2 gap-0.5 overflow-hidden rounded-md bg-zinc-800">
      {[0, 1, 2, 3].map((n) =>
        four[n] ? (
          <img key={n} src={withWidth(four[n], 200)} alt="" loading="lazy"
            className="aspect-square h-full w-full bg-zinc-900 object-contain" />
        ) : (
          <div key={n} className="bg-zinc-900" />
        ),
      )}
    </div>
  );
}

export function collectionPath(c) {
  return `/collections/${c.kind}/${c.id}`;
}

function CollectionCard({ c }) {
  const count = c.count == null ? '' : `${c.count} ${c.count === 1 ? 'book' : 'books'}`;
  return (
    <Link to={collectionPath(c)} className="group block space-y-1" aria-label={`${c.name}${count ? `, ${count}` : ''}`}>
      <Mosaic covers={c.covers} cover={c.picture || c.cover} name={c.name} />
      <p className="line-clamp-2 text-sm font-medium group-hover:text-sky-400">{c.name}</p>
      <p className="text-xs text-zinc-400">
        {count}
        {c.rule ? <span className="ml-1 rounded bg-zinc-800 px-1 text-sky-400">Automatic</span> : null}
      </p>
    </Link>
  );
}

function Shelf({ title, items, empty, children }) {
  return (
    <section className="space-y-3" aria-label={title}>
      <h3 className="text-lg font-semibold">{title}</h3>
      {children}
      {items && items.length === 0 && <p className="text-sm text-zinc-400">{empty}</p>}
      {items && items.length > 0 && (
        <div className="cover-grid">
          {items.map((c) => <CollectionCard key={`${c.kind}-${c.id}`} c={c} />)}
        </div>
      )}
    </section>
  );
}

// The Collections view: shared collections (admins make them; automatic ones
// keep themselves up to date), Kavita's comic collections, and the person's own.
export default function Collections({ user }) {
  const [data, setData] = useState(null);
  const [comics, setComics] = useState(null);
  const [error, setError] = useState(null);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    api('/collections')
      .then(setData)
      .catch((e) => setError(e.message));
    if (user && user.sees_comics) {
      api('/comics/collections')
        .then(setComics)
        .catch(() => setComics([]));
    }
  }, [user]);

  const make = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      const r = await api('/collections/mine', { method: 'POST', body: { name: name.trim() } });
      navigate(`/collections/mine/${r.id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-xl font-semibold">Collections</h2>
        {user && user.is_admin && <Link className="btn-quiet" to="/collections/automatic">Automatic collections</Link>}
      </div>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {!data && !error && <p className="text-sm text-zinc-400">Loading…</p>}
      {data && (
        <>
          <Shelf title="Yours" items={data.mine}
            empty="Only you see these. Make one here, or add a book to one from its page.">
            <form className="flex flex-wrap items-end gap-2" onSubmit={make} noValidate>
              <label className="space-y-1 text-sm">
                <span className="block text-zinc-400">New collection</span>
                <input className="field" maxLength={100} value={name} placeholder="Bedtime stories"
                  onChange={(e) => setName(e.target.value)} />
              </label>
              <button className="btn" disabled={busy || !name.trim()}>Make it</button>
            </form>
          </Shelf>
          <Shelf title="Shared" items={data.shared}
            empty={data.can_share
              ? 'None yet. Make one from a book’s page (Add to a collection), or set up automatic ones.'
              : 'None yet.'} />
          {comics && comics.length > 0 && <Shelf title="Comics" items={comics} />}
        </>
      )}
    </div>
  );
}
