import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import { t } from '../i18n.js';

// For admins: a small line when a newer Bookend is out (the server asks GitHub
// once a day; System > Updates has the notes). Dismissed per version, so the
// next release shows again.
export const DISMISSED_KEY = 'bookend.update.dismissed';

function dismissed() {
  try {
    return window.localStorage.getItem(DISMISSED_KEY);
  } catch {
    return null;
  }
}

export default function UpdateBanner() {
  const [info, setInfo] = useState(null);
  const [hidden, setHidden] = useState(dismissed);

  useEffect(() => {
    // Quietly nothing when the check is off, offline or not allowed.
    api('/admin/updates').then(setInfo).catch(() => {});
  }, []);

  if (!info || !info.newer || hidden === info.latest) return null;
  const dismiss = () => {
    try {
      window.localStorage.setItem(DISMISSED_KEY, info.latest);
    } catch {
      // private browsing: hidden until the page reloads
    }
    setHidden(info.latest);
  };
  return (
    <div role="status" className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-sky-500 bg-sky-500/10 px-3 py-2 text-sm text-zinc-100">
      <span>{t('{app} {version} is out. You have {running}.', { app: 'Bookend', version: info.latest, running: info.running })}</span>
      <Link className="text-sky-400 hover:underline" to="/system/updates">{t('What’s new')}</Link>
      <button type="button" className="btn-quiet ml-auto" onClick={dismiss}
        aria-label={t('Hide the note about {app} {version}', { app: 'Bookend', version: info.latest })}>
        {t('Hide')}
      </button>
    </div>
  );
}
