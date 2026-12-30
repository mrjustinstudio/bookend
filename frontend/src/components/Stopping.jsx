import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api.js';
import { t } from '../i18n.js';

// What the page shows after an admin picks Restart or Shut down in the
// account menu (DESIGN-RULES B1.4). Restart: "Restarting…", asking Bookend
// every second whether it has started again (its start stamp changes), then
// reloading the page by itself. Shut down: Bookend has stopped.

export const ASK_EVERY_MS = 1000;
export const GIVE_UP_MS = 2 * 60 * 1000;

const reloadPage = () => window.location.reload();

export default function Stopping({ kind, started, reload = reloadPage, now = Date.now }) {
  const titleId = useId();
  const box = useRef(null);
  const [late, setLate] = useState(false);
  const restarting = kind === 'restart';

  useEffect(() => {
    box.current?.focus();
  }, []);

  useEffect(() => {
    if (!restarting) return undefined;
    const since = now();
    let timer = null;
    let done = false;
    const ask = async () => {
      try {
        const r = await api('/system/lifecycle', { timeout: 3000 });
        if (done) return;
        if (r && r.started && r.started !== started) {
          done = true;
          reload();
          return;
        }
      } catch {
        // Still stopping or starting: ask again.
      }
      if (done) return;
      if (now() - since >= GIVE_UP_MS) setLate(true);
      timer = window.setTimeout(ask, ASK_EVERY_MS);
    };
    timer = window.setTimeout(ask, ASK_EVERY_MS);
    return () => {
      done = true;
      window.clearTimeout(timer);
    };
  }, [restarting, started, reload, now]);

  let title;
  let text;
  if (!restarting) {
    title = t('{app} has stopped', { app: 'Bookend' });
    text = t('Start it again the way you started it, then reload this page.');
  } else if (late) {
    title = t('{app} hasn’t come back yet', { app: 'Bookend' });
    text = t('It may still be starting. If it runs in {tool}, check that its container is running, then reload this page.', { tool: 'Docker' });
  } else {
    title = t('Restarting…');
    text = t('This page reloads by itself when {app} is back, usually within a minute.', { app: 'Bookend' });
  }
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-zinc-950/95 p-4" data-confirm="">
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={titleId}
        className="max-w-md space-y-3 text-center focus:outline-none">
        <h2 id={titleId} className="text-xl font-semibold">{title}</h2>
        <p role="status" className="text-sm text-zinc-300">{text}</p>
        {(late || !restarting) && (
          <button type="button" className="btn" onClick={reload}>{t('Reload')}</button>
        )}
      </div>
    </div>,
    document.body,
  );
}
