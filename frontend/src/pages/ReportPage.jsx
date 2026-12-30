import { useEffect, useState } from 'react';
import { useParams } from 'react-router';
import { api } from '../api.js';
import { t } from '../i18n.js';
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
      <h1 className="text-xl font-semibold">{title ? t('Report a problem: {title}', { title }) : t('Report a problem')}</h1>
      <ReportProblem itemId={id} />
    </div>
  );
}
