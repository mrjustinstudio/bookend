import { useEffect, useState } from 'react';
import { useParams, useSearchParams } from 'react-router';
import { api } from '../api.js';
import AddToCollection from '../components/AddToCollection.jsx';

// "Add to a collection" on a page of its own, for the phone app (which opens
// it from a book's or comic's screen). ?source=kavita for a comic series.
export default function CollectPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const source = params.get('source') === 'kavita' ? 'kavita' : 'abs';
  const [title, setTitle] = useState('');
  useEffect(() => {
    api(source === 'kavita' ? `/comics/series/${id}` : `/items/${id}`)
      .then((b) => setTitle((b && (b.title || b.name)) || ''))
      .catch(() => setTitle(''));
  }, [id, source]);
  return (
    <div className="space-y-4">
      <h2 className="text-xl font-semibold">Add to a collection{title ? `: ${title}` : ''}</h2>
      <AddToCollection itemId={id} source={source} />
    </div>
  );
}
