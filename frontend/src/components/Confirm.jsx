import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { t } from '../i18n.js';

// For pop-up panels that close on a click outside or on Esc: while a confirm
// dialog is open, those belong to the dialog, not to the panel under it.
export const dialogOpen = () => document.querySelector('[data-confirm]') !== null;

// The one way Bookend asks "are you sure?" (DESIGN-RULES A4), never the
// browser's own pop-up: a title naming the action, a sentence of what happens,
// Cancel, and the action in red. Esc, Cancel or a click outside closes it;
// while it's open, Tab stays inside it. Show it by rendering it, close it by
// not rendering it (onCancel, or after onConfirm finishes).
//
// onConfirm may return a promise: the buttons wait for it. `children` is the
// sentence; `more` holds anything extra to choose (a checkbox, say).
export default function ConfirmDialog({ title, children, action, onConfirm, onCancel, danger = true, busy = false, more }) {
  const titleId = useId();
  const textId = useId();
  const box = useRef(null);
  const cancel = useRef(null);
  const [working, setWorking] = useState(false);
  const waiting = busy || working;

  // Focus Cancel on opening (the safe choice), and give focus back on closing.
  useEffect(() => {
    const before = document.activeElement;
    cancel.current?.focus();
    return () => {
      if (before && typeof before.focus === 'function' && document.contains(before)) before.focus();
    };
  }, []);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        if (!waiting) onCancel();
      } else if (e.key === 'Tab' && box.current) {
        const all = [...box.current.querySelectorAll('button, input, select, textarea, a[href]')].filter((el) => !el.disabled);
        if (!all.length) return;
        const first = all[0];
        const last = all[all.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onCancel, waiting]);

  const yes = async () => {
    setWorking(true);
    try {
      await onConfirm();
    } finally {
      setWorking(false);
    }
  };

  return createPortal(
    <div data-confirm className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !waiting) onCancel(); }}>
      <div ref={box} role="alertdialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={textId}
        className="w-full max-w-md space-y-3 rounded-lg border border-zinc-800 bg-zinc-950 p-5 shadow-2xl">
        <h2 id={titleId} className="text-lg font-medium text-zinc-100">{title}</h2>
        <div id={textId} className="text-sm text-zinc-300">{children}</div>
        {more}
        <div className="flex flex-wrap justify-end gap-2 pt-2">
          <button ref={cancel} type="button" className="btn-quiet" onClick={onCancel} disabled={waiting}>{t('Cancel')}</button>
          <button type="button" className={danger ? 'btn btn-danger' : 'btn'} onClick={yes} disabled={waiting}>{action}</button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
