import { useEffect, useState } from 'react';
import { useParams } from 'react-router';
import { api } from '../api.js';
import ReportProblem from '../components/ReportProblem.jsx';

// "Report a problem" on a page of its own, for the phone app (which opens it
// from a book's screen).
export default function ReportPage() {
  const { id } = useParams();
  const [title, setTitle] = useState('');
  useEffect(() => {
    api(`/items/${id}`)
      .then((b) => setTitle((b && b.title) || ''))
      .catch(() => setTitle(''));
  }, [id]);
  return (
    <div className="space-y-4">
      <h2 className="text-xl font-semibold">Report a problem{title ? `: ${title}` : ''}</h2>
      <ReportProblem itemId={id} />
    </div>
  );
}
