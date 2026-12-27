import { useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import { BookGrid } from '../components/BookCard.jsx';
import SearchArea, { NothingFound, SearchButton, useSearching } from '../components/Searching.jsx';

// Looks in every library at once and puts the answers together.
export async function searchEverywhere(q) {
  const libs = await api('/libraries');
  const answers = await Promise.all(
    libs.map(async (lib) => ({ lib, r: await api(`/libraries/${lib.id}/search?${new URLSearchParams({ q })}`) })),
  );
  const books = [];
  const series = [];
  const authors = [];
  const seen = new Set();
  for (const { lib, r } of answers) {
    for (const b of r.books) {
      if (!seen.has(b.id)) {
        seen.add(b.id);
        books.push(b);
      }
    }
    for (const s of r.series) series.push({ ...s, library_id: lib.id, library: lib.name });
    for (const a of r.authors) {
      if (!authors.some((x) => x.id === a.id)) authors.push(a);
    }
  }
  return { books, series, authors };
}

export default function Search() {
  const [q, setQ] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const search = useSearching();

  const submit = (e) => {
    e.preventDefault();
    const words = q.trim();
    if (!words) return;
    setResult(null);
    setError(null);
    search.run({ words }, () => searchEverywhere(words), setResult, setError);
  };

  const nothing = result && !result.books.length && !result.series.length && !result.authors.length;
  return (
    <div className="space-y-5">
      <form onSubmit={submit} className="flex max-w-2xl gap-2">
        <input className="field" type="search" placeholder="Title, author or series" aria-label="Search"
          value={q} onChange={(e) => setQ(e.target.value)} />
        <SearchButton searching={search.searching} disabled={!q.trim()} />
      </form>
      <SearchArea search={search} shape="books" />
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {nothing && <NothingFound words={search.words} />}
      {result && result.authors.length > 0 && (
        <section className="space-y-2">
          <h3 className="font-medium">Authors</h3>
          <ul className="flex flex-wrap gap-2">
            {result.authors.map((a) => (
              <li key={a.id}><Link className="btn-quiet" to={`/author/${a.id}`}>{a.name}</Link></li>
            ))}
          </ul>
        </section>
      )}
      {result && result.series.length > 0 && (
        <section className="space-y-2">
          <h3 className="font-medium">Series</h3>
          <ul className="flex flex-wrap gap-2">
            {result.series.map((s) => (
              <li key={`${s.library_id}-${s.id}`}>
                <Link className="btn-quiet" to={`/series/${s.library_id}/${s.id}`}>{s.name}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {result && result.books.length > 0 && (
        <section className="space-y-2">
          <h3 className="font-medium">Books</h3>
          <BookGrid books={result.books} />
        </section>
      )}
    </div>
  );
}
