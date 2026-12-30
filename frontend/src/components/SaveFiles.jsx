import { withBase } from '../base.js';
import { inApp, tellApp } from '../inApp.js';
import { t } from '../i18n.js';

// Buttons that save a file the server sends (Your data, the move-over's list).
// Inside the phone app's page view a file can't be saved, so there it says
// where it can, and the app opens this page in the phone's browser (older
// apps ignore the button: the address is there to type).
export function SaveFiles({ page, children }) {
  if (!inApp()) return <div className="flex flex-wrap gap-2">{children}</div>;
  const address = `${window.location.origin}${withBase(page)}`;
  return (
    <div className="space-y-2">
      <p className="text-sm text-zinc-400">
        {t('Files can’t be saved inside the app. Open this page in your phone’s browser, sign in, and save it there: {address}', {
          address: <span key="a" className="break-all font-mono text-xs">{address}</span>,
        })}
      </p>
      <button type="button" className="btn-quiet" onClick={() => tellApp({ openInBrowser: page })}>
        {t('Open in the browser')}
      </button>
    </div>
  );
}
