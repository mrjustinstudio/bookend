import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router';
import { api } from '../api.js';
import { t, tp } from '../i18n.js';
import { SETUP_CHANGED } from '../events.js';

// For admins: "Setup not finished: 2 steps left" at the top of each page until
// every step on the setup checklist is done or skipped, or an admin hides it
// (DESIGN-RULES A6). A brand-new Bookend, with nothing connected and the
// checklist never opened, goes from Home straight to the checklist once.
export default function SetupReminder() {
  const { pathname } = useLocation();
  const [info, setInfo] = useState(null);

  // Asked again on each page, so a key saved on Connections counts at once.
  // "at" is the page it was asked on: leaving the checklist for Home mustn't
  // send the admin back on an answer from before the checklist counted as seen.
  useEffect(() => {
    let live = true;
    const load = () => api('/admin/setup').then((d) => live && setInfo({ ...d, at: pathname })).catch(() => {});
    load();
    window.addEventListener(SETUP_CHANGED, load);
    return () => {
      live = false;
      window.removeEventListener(SETUP_CHANGED, load);
    };
  }, [pathname]);

  if (!info || pathname === '/setup') return null;
  if (pathname === '/' && info.at === '/' && info.fresh && !info.seen && !info.hidden) return <Navigate to="/setup" replace />;
  if (info.hidden || info.left === 0) return null;

  const hide = () => {
    setInfo({ ...info, hidden: true });
    api('/admin/setup/hidden', { method: 'POST', body: { on: true } }).catch(() => {});
  };
  return (
    <div role="status" className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-sky-500 bg-sky-500/10 px-3 py-2 text-sm text-zinc-100">
      <span>{tp(info.left, 'Setup not finished: {n} step left.', 'Setup not finished: {n} steps left.')}</span>
      <Link className="text-sky-400 hover:underline" to="/setup">{t('Continue setup')}</Link>
      <button type="button" className="btn-quiet ml-auto" onClick={hide} aria-label={t('Hide the setup reminder')}>
        {t('Hide')}
      </button>
    </div>
  );
}
