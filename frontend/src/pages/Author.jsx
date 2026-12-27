import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { BookGrid } from '../components/BookCard.jsx';
import { plainText } from '../format.js';

export default function Author() {
  const { id } = useParams();
  const [author, setAuthor] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setAuthor(null);
    api(`/authors/${id}`)
      .then(setAuthor)
      .catch((e) => setError(e.message));
  }, [id]);

  if (error) return <p role="alert" className="text-sm text-red-400">{error}</p>;
  if (!author) return <p className="text-sm text-zinc-400">Loading…</p>;
  // Series links need a library; an author's books tell us which.
  const libraryId = author.items.length ? author.items[0].library_id : null;
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4">
        {author.image && <img src={author.image} alt="" className="h-20 w-20 rounded-full object-cover" />}
        <h2 className="text-2xl font-semibold">{author.name}</h2>
      </div>
      {author.description && <p className="max-w-3xl text-sm text-zinc-300">{plainText(author.description)}</p>}
      {libraryId && author.series.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Series">
          {author.series.map((s) => (
            <li key={s.id}><Link className="btn-quiet" to={`/series/${libraryId}/${s.id}`}>{s.name}</Link></li>
          ))}
        </ul>
      )}
      <BookGrid books={author.items} />
    </div>
  );
}
