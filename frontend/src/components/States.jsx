import { Fragment, createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { OFFLINE, ONLINE } from '../api.js';
import { withBase } from '../base.js';
import { Placeholders } from './Searching.jsx';
import { AlertIcon, CloseIcon, InfoIcon, LockIcon } from './icons.jsx';
import { N, t } from '../i18n.js';

// Every page's states, the same in all of our apps (DESIGN-RULES A3):
// loading placeholders shaped like the page, an empty list that says what goes
// there, "not set up" in grey with the button that fixes it, an error card with
// Try again, "not allowed" with a way home, a banner when Bookend can't be
// reached, and small toasts for things that finish.

// Try again, for a page that couldn't load: the page starts over, so it asks
// Bookend again (RetryScope sits around the pages, in App.jsx).
const RetryContext = createContext(null);

export function RetryScope({ children }) {
  const [round, setRound] = useState(0);
  const again = useCallback(() => setRound((n) => n + 1), []);
  return (
    <RetryContext.Provider value={again}>
      <Fragment key={round}>{children}</Fragment>
    </RetryContext.Provider>
  );
}

export const STILL_MS = 5000;
// Shown as t(STILL_LINE).
export const STILL_LINE = N('Still working…');

// Pulsing shapes in the page's own form within a moment, never the bare word
// "Loading…". After 5 seconds a line says it's still working.
export function Loading({ shape = 'books', count, label = t('Loading') }) {
  const [still, setStill] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setStill(true), STILL_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div role="status" aria-label={label} className="space-y-3">
      <Placeholders shape={shape} count={count} />
      {still && <p className="text-sm text-zinc-400">{t(STILL_LINE)}</p>}
    </div>
  );
}

function hintFor(status) {
  if (status === 502 || status === 503 || status === 504) {
    return t("Bookend couldn't get an answer from a server it reads from. Check that it's running, then try again.");
  }
  if (status === 404) return t('It may have been removed or renamed.');
  return null;
}

// Something went wrong loading a page or part of one: a plain sentence of what,
// what to check, Try again, and the technical words under "Show details".
// `error`: an ApiError (or any Error), or the message alone.
export function Problem({ error, onRetry, title = t("Couldn't load this") }) {
  const again = useContext(RetryContext);
  if (!error) return null;
  // Bookend says no for this person (a title above their age rating, a kind
  // not turned on for them): that's "not allowed", not something broken.
  if (typeof error === 'object' && error.status === 403) {
    return <NotAllowed title={t('Not for this profile')}>{error.message}</NotAllowed>;
  }
  const retry = onRetry || again;
  const message = typeof error === 'string' ? error : error?.message || t('Something went wrong.');
  const status = typeof error === 'object' && error ? error.status : undefined;
  const hint = hintFor(status);
  const details = status
    ? error.path ? t('Answer {status} for {path}', { status, path: error.path }) : t('Answer {status}', { status })
    : null;
  return (
    <div role="alert" className="card flex items-start gap-3 border-red-900/60">
      <span className="mt-0.5 text-red-400"><AlertIcon /></span>
      <div className="min-w-0 flex-1 space-y-2 text-sm">
        <p className="font-medium text-zinc-100">{title}</p>
        <p className="text-zinc-300">{message}</p>
        {hint && <p className="text-zinc-400">{hint}</p>}
        {(retry || details) && (
          <div className="flex flex-wrap items-center gap-3 pt-1">
            {retry && <button type="button" className="btn-quiet" onClick={retry}>{t('Try again')}</button>}
            {details && (
              <details className="text-zinc-400">
                <summary className="cursor-pointer">{t('Show details')}</summary>
                <p className="mt-1 font-mono text-xs break-all">{details}</p>
              </details>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// Nothing here yet: a small picture, one sentence, and the button that fills it.
export function Empty({ icon: Icon = InfoIcon, children, action }) {
  return (
    <div className="flex flex-col items-start gap-3 py-2 text-sm text-zinc-400">
      <span className="text-zinc-500"><Icon size={28} /></span>
      <p>{children}</p>
      {action}
    </div>
  );
}

// A part that needs setting up first: grey, never red, with a button straight
// to the right settings card (or, for people who can't set it up, who to ask).
// `level`: its title's heading level: 1 when the card is the whole page (a
// kind not set up), lower inside a page that has its own heading.
export function NotSetUp({ title, children, to, button, level = 1 }) {
  const Heading = `h${level}`;
  return (
    <div role="note" className="card flex items-start gap-3">
      <span className="mt-0.5 text-zinc-400"><InfoIcon /></span>
      <div className="min-w-0 flex-1 space-y-2 text-sm">
        {title && <Heading className="font-medium text-zinc-100">{title}</Heading>}
        <p className="text-zinc-300">{children}</p>
        {to && button && <Link className="btn mt-1" to={to}>{button}</Link>}
      </div>
    </div>
  );
}

// A page or title someone's account can't open says so, with a way home: never
// a silent jump to Home, and never "not found" for something that's there.
export function NotAllowed({ title = t("You can't open this"), children }) {
  return (
    <div role="alert" className="card flex max-w-2xl items-start gap-3">
      <span className="mt-0.5 text-zinc-400"><LockIcon /></span>
      <div className="min-w-0 flex-1 space-y-2 text-sm">
        <h1 className="font-medium text-zinc-100">{title}</h1>
        <p className="text-zinc-300">{children}</p>
        <Link className="btn-quiet mt-1" to="/">{t('Go to Home')}</Link>
      </div>
    </div>
  );
}

// An address that isn't a page.
export function NoSuchPage() {
  return (
    <NotAllowed title={t("There's no page here")}>
      {t('The address may be mistyped, or the page has moved.')}
    </NotAllowed>
  );
}

// --- Bookend itself can't be reached ---------------------------------------------

export const RETRY_MS = 5000;

// A banner across the top while Bookend can't be reached. Pages keep what they
// last showed; Bookend is asked again every few seconds until it answers.
export function ConnectionBanner() {
  const [lost, setLost] = useState(false);
  useEffect(() => {
    const off = () => setLost(true);
    const on = () => setLost(false);
    window.addEventListener(OFFLINE, off);
    window.addEventListener(ONLINE, on);
    return () => {
      window.removeEventListener(OFFLINE, off);
      window.removeEventListener(ONLINE, on);
    };
  }, []);
  useEffect(() => {
    if (!lost) return undefined;
    const timer = setInterval(() => {
      fetch(withBase('/api/system/health'), { credentials: 'same-origin' })
        .then(() => {
          setLost(false);
          window.dispatchEvent(new Event(ONLINE));
        })
        .catch(() => {});
    }, RETRY_MS);
    return () => clearInterval(timer);
  }, [lost]);
  if (!lost) return null;
  return (
    <div role="alert" className="mb-4 flex items-center gap-2 rounded-lg border border-amber-700 bg-amber-400/10 px-4 py-3 text-sm text-amber-300">
      <AlertIcon />
      <span>{t("Can't reach Bookend. Retrying…")}</span>
    </div>
  );
}

// --- toasts ------------------------------------------------------------------------

export const TOAST_MS = 5000;
const ToastContext = createContext(() => {});

// toast('Saved') for a thing that finished; toast(message, { error: true }) for
// one that failed (it stays until closed); `undo` adds an Undo button.
export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const next = useRef(0);
  const close = useCallback((id) => setToasts((all) => all.filter((item) => item.id !== id)), []);
  const toast = useCallback(
    (message, { error = false, undo } = {}) => {
      next.current += 1;
      const id = next.current;
      setToasts((all) => [...all.slice(-3), { id, message, error, undo }]);
      if (!error) setTimeout(() => close(id), TOAST_MS);
      return id;
    },
    [close],
  );
  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed right-4 bottom-24 z-50 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 sm:bottom-28">
        {toasts.map((item) => (
          <div key={item.id} role={item.error ? 'alert' : 'status'}
            className={`pointer-events-auto flex items-start gap-3 rounded-lg border px-4 py-3 text-sm shadow-lg ${
              item.error ? 'border-red-900 bg-zinc-900 text-red-300 light:bg-zinc-950' : 'border-zinc-700 bg-zinc-900 text-zinc-100 light:bg-zinc-950'
            }`}>
            <span className="min-w-0 flex-1 break-words">{item.message}</span>
            {item.undo && (
              <button type="button" className="font-medium text-sky-400 hover:underline"
                onClick={() => { close(item.id); item.undo(); }}>
                {t('Undo')}
              </button>
            )}
            <button type="button" aria-label={t('Close')} className="text-zinc-400 hover:text-zinc-100" onClick={() => close(item.id)}>
              <CloseIcon size={16} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
