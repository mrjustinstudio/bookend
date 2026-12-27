import { useEffect, useRef, useState } from 'react';
import { THEMES, THEME_NAMES, tintLayers } from '../reader/foliate.js';
import { RANGES } from '../reader/settings.js';
import { PRESETS, keepCustom, presetFor, readCustom } from '../reader/presets.js';
import { FullScreenIcon, GearIcon, LeaveFullScreenIcon } from './icons.jsx';

// Whether this screen has a mouse (it can point without touching).
const hasMouse = () => typeof window !== 'undefined' && Boolean(window.matchMedia) && window.matchMedia('(hover: hover)').matches;

/**
 * What a reader shows in full screen, over the page: with a mouse, a faint
 * button to leave (there's no tap); for a few seconds, how to get the bars
 * back. onLeave: shows the bars.
 */
export function FullScreenHelp({ hint, onLeave }) {
  return (
    <>
      <button type="button" aria-label="Leave full screen" title="Leave full screen (Esc)"
        onClick={(e) => { e.stopPropagation(); onLeave(); }}
        className="absolute right-3 top-3 z-20 hidden h-11 w-11 items-center justify-center rounded-full bg-zinc-900/80 text-zinc-200 opacity-40 hover:opacity-100 focus:opacity-100 [@media(hover:hover)]:flex">
        <LeaveFullScreenIcon size={20} />
      </button>
      {hint && (
        <p role="status" className="pointer-events-none absolute inset-x-0 bottom-6 z-20 mx-auto w-fit max-w-[90%] rounded-full bg-zinc-900/90 px-4 py-2 text-center text-sm text-zinc-100">
          {hasMouse() ? 'Press Esc, or the button at the top right, to show the bars again.' : 'Tap the middle of the page to show the bars again.'}
        </p>
      )}
    </>
  );
}

// Warmth and Dim, laid over a page (books and comics). See tintLayers.
export function Tint({ warmth, dim }) {
  const layers = tintLayers({ warmth, dim });
  return (
    <>
      {layers.warmth && <div aria-hidden="true" data-testid="warmth" className="pointer-events-none absolute inset-0 z-10" style={layers.warmth} />}
      {layers.dim && <div aria-hidden="true" data-testid="dim" className="pointer-events-none absolute inset-0 z-10" style={layers.dim} />}
    </>
  );
}

const TEXT_STEP = 10;
const SPACING_STEP = 0.1;

function Slider({ id, label, value, max, onChange, help }) {
  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between text-sm">
        <label htmlFor={id} className="text-zinc-300">{label}</label>
        <span className="text-zinc-400">{value ? `${value}%` : 'Off'}</span>
      </div>
      <input id={id} type="range" className="h-9 w-full accent-sky-500" min={0} max={max} step={5} value={value}
        onChange={(e) => onChange(Number(e.target.value))} aria-describedby={`${id}-help`} />
      <p id={`${id}-help`} className="text-xs text-zinc-500">{help}</p>
    </div>
  );
}

// One of a few choices, side by side.
function Choice({ id, label, value, options, onChange }) {
  return (
    <div className="space-y-1">
      <p className="text-sm text-zinc-300" id={id}>{label}</p>
      <div className="flex gap-1.5" role="radiogroup" aria-labelledby={id}>
        {options.map(([key, name]) => (
          <button key={key} type="button" role="radio" aria-checked={value === key} onClick={() => onChange(key)}
            className={`min-h-11 flex-1 rounded-md border px-1 text-xs leading-tight ${value === key ? 'border-sky-400 text-sky-300' : 'border-zinc-700 text-zinc-300'}`}>
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}

// The book presets, and Custom: the reader's own mix, which comes back when
// picked again after trying a preset.
function Presets({ looks }) {
  const s = looks.settings;
  const current = presetFor(s);
  // While the settings are the reader's own, this device keeps them.
  useEffect(() => {
    if (current === 'custom') keepCustom(s);
  }, [current, s]);
  const custom = current === 'custom' ? null : readCustom();
  const tile = (on) => `flex min-h-14 flex-col items-start justify-center rounded-md border-2 px-2 py-1 text-left ${on ? 'border-sky-400' : 'border-zinc-700'}`;
  return (
    <div className="space-y-1">
      <p className="text-sm text-zinc-300" id="looks-presets">Presets</p>
      <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-labelledby="looks-presets">
        {PRESETS.map((p) => {
          const t = THEMES[p.values.theme];
          const on = current === p.id;
          return (
            <button key={p.id} type="button" role="radio" aria-checked={on} aria-describedby={`preset-${p.id}`}
              onClick={() => looks.change(p.values)} className={tile(on)} style={{ background: t.bg, color: t.fg }}>
              <span className={`text-sm leading-tight ${p.values.font === 'sans' ? 'font-sans' : 'font-serif'}`}>{p.label}</span>
              <span id={`preset-${p.id}`} aria-hidden="true" className="text-[0.7rem] leading-tight opacity-75">{p.note}</span>
            </button>
          );
        })}
        <button type="button" role="radio" aria-checked={current === 'custom'} aria-describedby="preset-custom"
          disabled={current !== 'custom' && !custom} onClick={() => custom && looks.change(custom)}
          className={`${tile(current === 'custom')} bg-zinc-900 text-zinc-200 disabled:opacity-50`}>
          <span className="text-sm leading-tight">Custom</span>
          <span id="preset-custom" aria-hidden="true" className="text-[0.7rem] leading-tight text-zinc-400">
            {custom || current === 'custom' ? 'Your own mix' : 'Change anything below'}
          </span>
        </button>
      </div>
    </div>
  );
}

// A number with smaller and bigger buttons.
function Stepper({ label, shown, less, more, onLess, onMore, canLess, canMore, lessText, moreText }) {
  return (
    <div className="flex items-center gap-2">
      <span className="flex-1 text-sm text-zinc-300">{label}</span>
      <button type="button" className="btn-quiet h-11 w-11 px-0" aria-label={less} disabled={!canLess} onClick={onLess}>
        <span aria-hidden="true" className="font-serif text-sm">{lessText}</span>
      </button>
      <span className="w-12 text-center text-sm text-zinc-400" aria-live="polite">{shown}</span>
      <button type="button" className="btn-quiet h-11 w-11 px-0" aria-label={more} disabled={!canMore} onClick={onMore}>
        <span aria-hidden="true" className="font-serif text-lg">{moreText}</span>
      </button>
    </div>
  );
}

/**
 * The readers' settings: a gear at the top right and its panel, with every
 * reading option in one place. Changes show at once.
 * - looks: what useReaderSettings() returns.
 * - kind: 'book' (text: size, font, spacing, margins, pages or scrolling),
 *   'fixed' (PDFs and other fixed pages: none of those) or 'comic' (how
 *   pages fit and which way they go).
 * - onFullScreen: hides the bars (see reader/bars.js).
 */
export default function LooksButton({ looks, kind = 'book', onFullScreen }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  const button = useRef(null);
  const s = looks.settings;

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => box.current && !box.current.contains(e.target) && setOpen(false);
    const onKey = (e) => {
      if (e.key !== 'Escape') return;
      setOpen(false);
      if (button.current) button.current.focus();
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const size = Number(s.text_size) || 100;
  const spacing = Number(s.line_spacing) || 1.5;
  const [lowSize, highSize] = RANGES.text_size;
  const [lowSpacing, highSpacing] = RANGES.line_spacing;
  return (
    <div ref={box} className="relative shrink-0">
      <button ref={button} type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-controls="reading-settings"
        aria-label="Reading settings" title="Reading settings"
        className="inline-flex h-11 min-w-11 items-center justify-center rounded-md px-2 text-zinc-200 hover:bg-zinc-800">
        <GearIcon size={24} />
      </button>
      {open && (
        <div id="reading-settings" role="group" aria-label="Reading settings"
          className="absolute right-0 top-full z-50 mt-1 max-h-[calc(100dvh-5rem)] w-76 max-w-[calc(100vw-1.5rem)] space-y-4 overflow-y-auto overscroll-contain rounded-lg border border-zinc-800 bg-zinc-950 p-3 shadow-2xl">
          {onFullScreen && (
            <button type="button" className="btn-quiet w-full gap-2" onClick={() => { setOpen(false); onFullScreen(); }}>
              <FullScreenIcon size={20} />
              Full screen
            </button>
          )}
          {kind === 'book' && <Presets looks={looks} />}
          {kind === 'book' && <p className="border-t border-zinc-800 pt-3 text-xs uppercase tracking-wide text-zinc-500">Adjust</p>}
          <div className="space-y-1">
            <p className="text-sm text-zinc-300" id="looks-theme">Theme</p>
            <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-labelledby="looks-theme">
              {THEME_NAMES.map((name) => {
                const t = THEMES[name];
                const on = s.theme === name;
                return (
                  <button key={name} type="button" role="radio" aria-checked={on} onClick={() => looks.change({ theme: name })}
                    className={`flex h-14 flex-col items-center justify-center rounded-md border-2 text-xs ${on ? 'border-sky-400' : 'border-zinc-700'}`}
                    style={{ background: t.bg, color: t.fg }}>
                    <span aria-hidden="true" className="font-serif text-base leading-none">Aa</span>
                    <span className="mt-1">{t.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
          {kind === 'book' && (
            <>
              <Stepper label="Text size" shown={`${size}%`} less="Smaller text" more="Bigger text" lessText="A−" moreText="A+"
                canLess={size > lowSize} canMore={size < highSize}
                onLess={() => looks.change({ text_size: size - TEXT_STEP })} onMore={() => looks.change({ text_size: size + TEXT_STEP })} />
              <Choice id="looks-font" label="Font" value={s.font} onChange={(font) => looks.change({ font })}
                options={[['book', 'The book’s'], ['serif', 'Serif'], ['sans', 'Sans serif']]} />
              <Stepper label="Line spacing" shown={String(Number(spacing.toFixed(2)))} less="Less space between lines" more="More space between lines"
                lessText="−" moreText="+" canLess={spacing > lowSpacing} canMore={spacing < highSpacing}
                onLess={() => looks.change({ line_spacing: spacing - SPACING_STEP })}
                onMore={() => looks.change({ line_spacing: spacing + SPACING_STEP })} />
              <Choice id="looks-margins" label="Margins" value={s.margins} onChange={(margins) => looks.change({ margins })}
                options={[['small', 'Small'], ['medium', 'Medium'], ['large', 'Large']]} />
              <Choice id="looks-layout" label="Turning pages" value={s.layout} onChange={(layout) => looks.change({ layout })}
                options={[['pages', 'Tap or swipe'], ['scroll', 'Scroll down']]} />
            </>
          )}
          {kind === 'comic' && (
            <>
              <Choice id="looks-fit" label="Fit each page to" value={s.comic_fit} onChange={(comicFit) => looks.change({ comic_fit: comicFit })}
                options={[['screen', 'The screen'], ['width', 'The width'], ['height', 'The height']]} />
              <Choice id="looks-direction" label="Page order" value={s.comic_direction}
                onChange={(direction) => looks.change({ comic_direction: direction })}
                options={[['auto', 'Auto'], ['ltr', 'Left to right'], ['rtl', 'Right to left']]} />
              <p className="-mt-2 text-xs text-zinc-500">Auto: right to left for manga, left to right for the rest.</p>
            </>
          )}
          <Slider id="looks-warmth" label="Warmth" value={Number(s.warmth) || 0} max={100}
            onChange={(warmth) => looks.change({ warmth })} help="Less blue light: the page turns amber." />
          <Slider id="looks-dim" label="Dim" value={Number(s.dim) || 0} max={80}
            onChange={(dim) => looks.change({ dim })} help="Darker than the screen goes by itself." />
          <label className="check">
            <input type="checkbox" className="h-5 w-5 accent-sky-500" checked={looks.thisDevice}
              onChange={(e) => looks.setThisDeviceOnly(e.target.checked)} />
            <span className="text-sm">Just on this device</span>
          </label>
          <p className="-mt-2 text-xs text-zinc-500">
            {looks.thisDevice
              ? 'Kept here only. Your other devices keep your account’s settings.'
              : 'Saved with your account, so your other devices use them too.'}
          </p>
          {looks.saveError && <p role="alert" className="text-xs text-red-400">{looks.saveError}</p>}
        </div>
      )}
    </div>
  );
}
