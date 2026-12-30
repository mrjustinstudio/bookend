import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import { version } from '../../package.json';
import { api } from '../api.js';
import { N, labels, t, tp } from '../i18n.js';
import { inApp } from '../inApp.js';
import { LOOK_CHOICES, setLookChoice, useLook } from '../look.js';
import { Card, CardBody, CardGrid, CardHead, SavedList, useFocusOnEdit } from '../components/SettingsCards.jsx';
import { usePlayer } from '../player/PlayerContext.jsx';
import { fromServer } from '../player/settings.js';
import { readDeviceLooks, writeDeviceLooks } from '../reader/settings.js';
import { Loading, Problem } from '../components/States.jsx';

// Settings, laid out like Requestarr's: a row of tabs across the top (a
// drop-down on a phone), each section its own page under /settings/<section>,
// its cards in a grid, and the version underneath. Player and Reading are
// everyone's own amounts. Bookend's version is on My account (About) and, for
// admins, System > Status. What runs the server (Users, Connections, Backups)
// is in the sidebar's Admin section.

// Every setting, with the range the server accepts. "group" is where the
// server keeps it: the player's amounts, or how the readers look.
// Titles, labels, options' words and help are marked with N() and shown with
// t(); the English stays the key the code compares (titles, '0 turns it off.').
const GROUPS = [
  {
    title: N('Speed'),
    fields: [
      { key: 'speed', label: N('Usual speed'), kind: 'number', min: 0.5, max: 3, step: 0.05, unit: '×' },
      {
        key: 'speed_step', label: N('The − and + buttons change it by'), kind: 'select',
        options: [['0.05', '0.05×'], ['0.1', '0.1×'], ['0.25', '0.25×']],
      },
      { key: 'remember_speed_per_book', label: N('Remember the speed for each book'), kind: 'check' },
    ],
  },
  {
    title: N('Buttons'),
    fields: [
      { key: 'rewind_seconds', label: N('Rewind button'), kind: 'number', min: 5, max: 60, unit: 's' },
      { key: 'forward_seconds', label: N('Skip-forward button'), kind: 'number', min: 5, max: 120, unit: 's' },
      {
        key: 'double_tap_forward_seconds', label: N('Double-tap the right of the cover to skip'), kind: 'number',
        min: 0, max: 120, unit: 's', help: N('0 turns it off.'),
      },
      {
        key: 'double_tap_back_seconds', label: N('Double-tap the left of the cover to rewind'), kind: 'number',
        min: 0, max: 60, unit: 's', help: N('0 turns it off.'),
      },
      {
        key: 'restart_chapter_after_seconds', label: N('“Previous chapter” restarts the chapter when you’re further in than'),
        kind: 'number', min: 0, max: 30, unit: 's',
      },
      {
        key: 'headphone_buttons', label: N('Next and previous on headphones, in the car and on the lock screen'),
        kind: 'select', options: [['skip', N('Skip and rewind the seconds above'), N('Skip and rewind')], ['chapter', N('Change chapter')]],
        help: N('For the website. The phone apps can’t change chapter from there yet: they always skip and rewind.'),
        // The phone's audio player only offers next and previous for lists of
        // tracks, so the apps can't follow this; their pages leave it out.
        webOnly: true,
      },
    ],
    // What the phone apps show instead of the setting above.
    appNote: N('In the app, the lock screen and car show rewind and skip buttons that jump by the seconds above. Changing chapter from there isn’t possible in the app yet.'),
  },
  {
    title: N('Sleep timer'),
    fields: [
      { key: 'sleep_minutes', label: N('Choices, in minutes'), kind: 'list', help: N('Up to 8, like 5, 10, 30. “End of chapter” is always there.') },
      { key: 'sleep_fade_seconds', label: N('Fade out over the last'), kind: 'number', min: 0, max: 120, unit: 's' },
    ],
  },
  {
    title: N('Your place'),
    fields: [
      { key: 'save_every_seconds', label: N('Save your place while playing every'), kind: 'number', min: 5, max: 60, unit: 's' },
    ],
  },
  {
    title: N('Reading books'),
    group: 'reader',
    fields: [
      {
        key: 'font', label: N('Font'), kind: 'select',
        options: [['book', N('The book’s own')], ['serif', N('Serif')], ['sans', N('Sans serif')]],
      },
      { key: 'text_size', label: N('Text size'), kind: 'number', min: 70, max: 250, step: 5, unit: '%' },
      { key: 'line_spacing', label: N('Line spacing'), kind: 'number', min: 1, max: 2.5, step: 0.05, unit: '' },
      {
        key: 'margins', label: N('Margins'), kind: 'select',
        options: [['small', N('Small')], ['medium', N('Medium')], ['large', N('Large')]],
      },
      {
        key: 'theme', label: N('Theme'), kind: 'select', help: N('For books, and the space around comic pages.'),
        options: [
          ['light', N('Light')], ['sepia', N('Sepia')], ['dark', N('Dark')], ['black', N('Black (for OLED screens)')],
          ['eink', N('E-Ink (black on white, nothing moves)')], ['night', N('Night (amber on black, little blue light)')],
        ],
      },
      {
        key: 'warmth', label: N('Warmth'), kind: 'number', min: 0, max: 100, step: 5, unit: '%',
        help: N('Turns the page amber, in books and comics.'),
      },
      { key: 'dim', label: N('Dim'), kind: 'number', min: 0, max: 80, step: 5, unit: '%', help: N('Darker than the screen goes by itself.') },
      {
        key: 'layout', label: N('Turning pages'), kind: 'select',
        options: [['pages', N('Tap or swipe to turn pages')], ['scroll', N('Scroll down the book')]],
      },
    ],
  },
  {
    title: N('Reading comics'),
    group: 'reader',
    fields: [
      {
        key: 'comic_fit', label: N('Fit each page to'), kind: 'select',
        options: [['screen', N('The screen')], ['width', N('The width')], ['height', N('The height')]],
      },
      {
        key: 'comic_direction', label: N('Page order'), kind: 'select',
        options: [['auto', N('Right to left for manga, left to right for the rest')], ['ltr', N('Always left to right')], ['rtl', N('Always right to left')]],
      },
      {
        key: 'comic_spread', label: N('Pages at a time'), kind: 'select',
        options: [['auto', N('Two when the screen is wide, one when it’s upright')], ['single', N('Always one')], ['double', N('Always two')]],
      },
    ],
  },
];
GROUPS.forEach((g) => g.fields.forEach((f) => { f.group = g.group || 'player'; }));

// One line on what each card is for (by the card's English title).
const ABOUT_GROUP = labels({
  Speed: N('How fast books play, and how the speed buttons step.'),
  Buttons: N('How far rewind, skip and the double-taps jump, and what headphone buttons do.'),
  // In the phone apps, which leave out the headphone setting.
  'Buttons in the app': N('How far rewind, skip and the double-taps jump.'),
  'Sleep timer': N('The timer’s choices, and how gently it fades out.'),
  'Your place': N('How often your place is saved while you listen, for your other devices.'),
  'Reading books': N('How ebooks look in the reader.'),
  'Reading comics': N('How comic pages fit, and which way they turn.'),
});

// Shorter names for the saved lists, where the form's label is long.
const SHORT = {
  speed_step: N('The − and + buttons'),
  remember_speed_per_book: N('Speed for each book'),
  double_tap_forward_seconds: N('Double-tap right'),
  double_tap_back_seconds: N('Double-tap left'),
  restart_chapter_after_seconds: N('“Previous chapter” restarts after'),
  headphone_buttons: N('Headphones and car'),
  sleep_minutes: N('Choices'),
  sleep_fade_seconds: N('Fades out over'),
  save_every_seconds: N('Saved every'),
  comic_fit: N('Fits each page to'),
};

// A saved value as the list shows it.
function shown(field, value) {
  if (value === undefined || value === null) return '–';
  if (field.kind === 'check') return value ? t('Remembered') : t('Not remembered');
  if (field.kind === 'list') return t('{list} minutes', { list: value.join(', ') });
  if (field.kind === 'select') {
    const option = field.options.find(([v]) => String(v) === String(value));
    // A third entry is a shorter name for the saved list.
    return option ? t(option[2] || option[1]) : String(value);
  }
  if (field.help === '0 turns it off.' && Number(value) === 0) return t('Off');
  if (field.unit === 's') return tp(value, '{n} second', '{n} seconds');
  return `${value}${field.unit || ''}`;
}
const FIELDS = GROUPS.flatMap((g) => g.fields);

function toForm(data, fields = FIELDS) {
  const form = {};
  fields.forEach(({ key, kind, group }) => {
    if (!data[group]) return;
    const value = data[group][key];
    if (kind === 'check') form[key] = Boolean(value);
    else if (kind === 'list') form[key] = (value || []).join(', ');
    else form[key] = String(value);
  });
  return form;
}

// The form back into settings, or a message saying what to fix.
function fromForm(form, fields = FIELDS) {
  const out = { player: {}, reader: {} };
  for (const { key, kind, label, group } of fields) {
    if (!(key in form)) continue;
    const value = form[key];
    const player = out[group];
    if (kind === 'check') {
      player[key] = value;
    } else if (kind === 'list') {
      const minutes = value.split(/[\s,]+/).filter(Boolean).map(Number);
      if (!minutes.length || minutes.some((m) => !Number.isInteger(m))) {
        return { problem: t('Sleep timer choices: write whole minutes, like 5, 10, 30.') };
      }
      player[key] = minutes;
    } else if (kind === 'number' || key === 'speed_step') {
      const n = Number(value);
      if (value === '' || Number.isNaN(n)) return { problem: t('{label}: write a number.', { label: t(label) }) };
      player[key] = n;
    } else {
      player[key] = value;
    }
  }
  return { changes: out };
}

function Field({ field, value, onChange, inputRef }) {
  const id = `setting-${field.key}`;
  let range = null;
  if (field.kind === 'number') {
    range = field.unit === 's'
      ? t('{min} to {max} seconds.', { min: field.min, max: field.max })
      : t('{min} to {max}{unit}.', { min: field.min, max: field.max, unit: field.unit || '' });
  }
  const help = [range, field.help && t(field.help)].filter(Boolean).join(' ');
  if (field.kind === 'check') {
    return (
      <label htmlFor={id} className="check">
        <input id={id} ref={inputRef} type="checkbox" className="h-5 w-5 accent-sky-500" checked={value}
          onChange={(e) => onChange(e.target.checked)} />
        <span className="text-sm">{t(field.label)}</span>
      </label>
    );
  }
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm text-zinc-300">{t(field.label)}</label>
      {field.kind === 'select' ? (
        <select id={id} ref={inputRef} className="field sm:max-w-xs" value={value} onChange={(e) => onChange(e.target.value)}>
          {field.options.map(([v, text]) => <option key={v} value={v}>{t(text)}</option>)}
        </select>
      ) : (
        <input id={id} ref={inputRef} className={field.kind === 'number' ? 'field max-w-40' : 'field'} value={value}
          onChange={(e) => onChange(e.target.value)}
          type={field.kind === 'number' ? 'number' : 'text'} inputMode={field.kind === 'number' ? 'decimal' : 'text'}
          min={field.min} max={field.max} step={field.step || 1} aria-describedby={help ? `${id}-help` : undefined} />
      )}
      {help && <p id={`${id}-help`} className="text-xs text-zinc-500">{help}</p>}
    </div>
  );
}

export const SECTIONS = [
  { to: 'player', label: N('Player') },
  { to: 'reading', label: N('Reading') },
  // The phone apps have their own Appearance choice (More), so their pages leave it out.
  { to: 'appearance', label: N('Appearance'), web: true },
];

const tab = ({ isActive }) =>
  `shrink-0 whitespace-nowrap border-b-2 px-4 py-2 text-sm transition-colors ${
    isActive ? 'border-sky-400 text-sky-400' : 'border-transparent text-zinc-400 hover:text-zinc-100'
  }`;

export default function Settings({ user }) {
  const sections = SECTIONS.filter((s) => (!s.admin || (user && user.is_admin)) && !(s.web && inApp()));
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const current = sections.find((s) => pathname.startsWith(`/settings/${s.to}`))?.to || sections[0].to;
  return (
    <div className="space-y-6">
      <h1 className="sr-only">{t('Settings')}</h1>
      {/* A phone gets a drop-down instead of the tabs, so nothing wraps or hides off the edge. */}
      <select className="field sm:hidden" aria-label={t('Settings section')} value={current}
        onChange={(e) => navigate(`/settings/${e.target.value}`)}>
        {sections.map((s) => <option key={s.to} value={s.to}>{t(s.label)}</option>)}
      </select>
      {/* The grey line is a shadow, not a border, so the chosen tab's underline sits on it. */}
      <nav aria-label={t('Settings sections')} className="hidden overflow-x-auto shadow-[inset_0_-1px_0_var(--color-zinc-800)] sm:flex">
        {sections.map((s) => (
          <NavLink key={s.to} to={s.to} className={tab}>{t(s.label)}</NavLink>
        ))}
      </nav>
      <Outlet />
      <p className="text-xs text-zinc-500">Bookend {version}</p>
    </div>
  );
}

// One card of amounts (Speed, Buttons…): what's saved, and Edit to change it.
// Save sends only this card's amounts.
function AmountsCard({ group: whole, data, onSaved }) {
  // The phone apps' pages leave out what only the website can do.
  const app = inApp();
  const group = app ? { ...whole, fields: whole.fields.filter((f) => !f.webOnly) } : whole;
  const about = (app && ABOUT_GROUP[`${whole.title} in the app`]) || ABOUT_GROUP[whole.title];
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  const first = useFocusOnEdit(editing);
  const where = group.group || 'player';
  const id = `card-${group.title.toLowerCase().replace(/\W+/g, '-')}`;

  const edit = () => {
    setForm(toForm(data, group.fields));
    setError(null);
    setNotice(null);
    setEditing(true);
  };

  const save = async (e) => {
    e.preventDefault();
    const { changes, problem } = fromForm(form, group.fields);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onSaved(await api('/me/settings', { method: 'PATCH', body: { [where]: changes[where] } }));
      setEditing(false);
      setNotice(t('Saved. Your other devices use these the next time they open {name}.', { name: 'Bookend' }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card labelledBy={id}>
      <CardHead id={id} title={t(group.title)} onEdit={!editing && edit}>{about}</CardHead>
      <CardBody>
        {!editing ? (
          <SavedList label={t('{title}, saved', { title: t(group.title) })}
            rows={group.fields.map((f) => [t(SHORT[f.key] || f.label), shown(f, data[where][f.key])])} />
        ) : (
          <form className="space-y-4" onSubmit={save} noValidate>
            {group.fields.map((field, i) => (
              <Field key={field.key} field={field} value={form[field.key]} inputRef={i === 0 ? first : undefined}
                onChange={(value) => setForm((f) => ({ ...f, [field.key]: value }))} />
            ))}
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="btn" disabled={busy}>{t('Save')}</button>
              <button type="button" className="btn-quiet" disabled={busy} onClick={() => setEditing(false)}>{t('Cancel')}</button>
            </div>
          </form>
        )}
        {app && group.appNote && <p className="text-sm text-zinc-400">{t(group.appNote)}</p>}
        {notice && !editing && <p role="status" className="text-sm text-emerald-400">{notice}</p>}
      </CardBody>
    </Card>
  );
}

// A tab of amounts (the player's or the readers'): a card for each group, and
// a way back to the usual amounts for this tab only.
function AmountsSection({ group, children }) {
  const [, player] = usePlayer();
  const groups = GROUPS.filter((g) => (g.group || 'player') === group);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  // A new key after a reset closes every card's form and drops its note.
  const [round, setRound] = useState(0);

  const show = (r) => {
    setData(r);
    player.useSettings(fromServer(r.player));
  };

  useEffect(() => {
    api('/me/settings').then(show).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const reset = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      show(await api(`/me/settings?group=${group}`, { method: 'DELETE' }));
      setRound((n) => n + 1);
      setNotice(t('Back to the usual amounts.'));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (!data) {
    return error ? <Problem error={error} /> : <Loading shape="cards" />;
  }

  return (
    <div className="space-y-6">
      {children}
      <CardGrid>
        {groups.filter((g) => data[g.group || 'player']).map((g) => (
          <AmountsCard key={`${g.title}-${round}`} group={g} data={data} onSaved={show} />
        ))}
      </CardGrid>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button type="button" className="btn-quiet" disabled={busy} onClick={reset}>{t('Back to the usual amounts')}</button>
        <p className="text-sm text-zinc-400">{t('Saved with your account, so every device you sign in on uses them.')}</p>
      </div>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {notice && <p role="status" className="text-sm text-emerald-400">{notice}</p>}
    </div>
  );
}

// Settings > Player: speed, buttons, sleep timer and how often your place is saved.
export function PlayerSettings() {
  return <AmountsSection group="player" />;
}

// Settings > Reading: how books and comics look.
export function ReadingSettings() {
  const [deviceLooks, setDeviceLooks] = useState(readDeviceLooks);
  return (
    <AmountsSection group="reader">
      {deviceLooks && (
        <div className="card space-y-2 border-amber-700/60" role="note">
          <p className="text-sm">
            {t('This device keeps its own reading settings, chosen with “Just on this device” under the reader’s gear. The amounts below are your account’s, used on your other devices.')}
          </p>
          <button type="button" className="btn-quiet" onClick={() => {
            writeDeviceLooks(null);
            setDeviceLooks(null);
          }}>{t('Use my account’s settings here too')}</button>
        </div>
      )}
    </AmountsSection>
  );
}

// Settings > Appearance: light or dark pages, kept in this browser. Changes
// at once: there's nothing to lose by a stray tap.
export function AppearanceSettings() {
  const { choice, look } = useLook();
  return (
    <CardGrid>
      <Card labelledBy="appearance-look">
        <CardHead id="appearance-look" title={t('Appearance')} pill={look === 'light' ? t('Light now') : t('Dark now')} tone="quiet">
          {t('Light or dark pages, kept in this browser. A book’s own page colours are under Reading.')}
        </CardHead>
        <CardBody>
          <fieldset>
            <legend className="sr-only">{t('Look')}</legend>
            {LOOK_CHOICES.map((c) => (
              <label key={c.value} className="check">
                <input type="radio" name="look" value={c.value} className="h-5 w-5 shrink-0 accent-sky-500"
                  checked={choice === c.value} onChange={() => setLookChoice(c.value)} />
                <span>
                  {t(c.label)}
                  {c.help && <span className="block text-xs text-zinc-500">{t(c.help)}</span>}
                </span>
              </label>
            ))}
          </fieldset>
        </CardBody>
      </Card>
    </CardGrid>
  );
}

