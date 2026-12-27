import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import { version } from '../../package.json';
import { api } from '../api.js';
import { Card, CardBody, CardGrid, CardHead, SavedList, useFocusOnEdit } from '../components/SettingsCards.jsx';
import { usePlayer } from '../player/PlayerContext.jsx';
import { fromServer } from '../player/settings.js';
import { readDeviceLooks, writeDeviceLooks } from '../reader/settings.js';

// Settings, laid out like Requestarr's: a row of tabs across the top (a
// drop-down on a phone), each section its own page under /settings/<section>,
// its cards in a grid, and the version underneath. Player and Reading are
// everyone's own amounts; Users and Connections are for admins; About says
// which Bookend this is and where to get help.

// Every setting, with the range the server accepts. "group" is where the
// server keeps it: the player's amounts, or how the readers look.
const GROUPS = [
  {
    title: 'Speed',
    fields: [
      { key: 'speed', label: 'Usual speed', kind: 'number', min: 0.5, max: 3, step: 0.05, unit: '×' },
      {
        key: 'speed_step', label: 'The − and + buttons change it by', kind: 'select',
        options: [['0.05', '0.05×'], ['0.1', '0.1×'], ['0.25', '0.25×']],
      },
      { key: 'remember_speed_per_book', label: 'Remember the speed for each book', kind: 'check' },
    ],
  },
  {
    title: 'Buttons',
    fields: [
      { key: 'rewind_seconds', label: 'Rewind button', kind: 'number', min: 5, max: 60, unit: 's' },
      { key: 'forward_seconds', label: 'Skip-forward button', kind: 'number', min: 5, max: 120, unit: 's' },
      {
        key: 'double_tap_forward_seconds', label: 'Double-tap the right of the cover to skip', kind: 'number',
        min: 0, max: 120, unit: 's', help: '0 turns it off.',
      },
      {
        key: 'double_tap_back_seconds', label: 'Double-tap the left of the cover to rewind', kind: 'number',
        min: 0, max: 60, unit: 's', help: '0 turns it off.',
      },
      {
        key: 'restart_chapter_after_seconds', label: '“Previous chapter” restarts the chapter when you’re further in than',
        kind: 'number', min: 0, max: 30, unit: 's',
      },
      {
        key: 'headphone_buttons', label: 'Next and previous on headphones, in the car and on the lock screen',
        kind: 'select', options: [['skip', 'Skip and rewind the seconds above', 'Skip and rewind'], ['chapter', 'Change chapter']],
      },
    ],
  },
  {
    title: 'Sleep timer',
    fields: [
      { key: 'sleep_minutes', label: 'Choices, in minutes', kind: 'list', help: 'Up to 8, like 5, 10, 30. “End of chapter” is always there.' },
      { key: 'sleep_fade_seconds', label: 'Fade out over the last', kind: 'number', min: 0, max: 120, unit: 's' },
    ],
  },
  {
    title: 'Your place',
    fields: [
      { key: 'save_every_seconds', label: 'Save your place while playing every', kind: 'number', min: 5, max: 60, unit: 's' },
    ],
  },
  {
    title: 'Reading books',
    group: 'reader',
    fields: [
      {
        key: 'font', label: 'Font', kind: 'select',
        options: [['book', 'The book’s own'], ['serif', 'Serif'], ['sans', 'Sans serif']],
      },
      { key: 'text_size', label: 'Text size', kind: 'number', min: 70, max: 250, step: 5, unit: '%' },
      { key: 'line_spacing', label: 'Line spacing', kind: 'number', min: 1, max: 2.5, step: 0.05, unit: '' },
      {
        key: 'margins', label: 'Margins', kind: 'select',
        options: [['small', 'Small'], ['medium', 'Medium'], ['large', 'Large']],
      },
      {
        key: 'theme', label: 'Theme', kind: 'select', help: 'For books, and the space around comic pages.',
        options: [
          ['light', 'Light'], ['sepia', 'Sepia'], ['dark', 'Dark'], ['black', 'Black (for OLED screens)'],
          ['eink', 'E-Ink (black on white, nothing moves)'], ['night', 'Night (amber on black, little blue light)'],
        ],
      },
      {
        key: 'warmth', label: 'Warmth', kind: 'number', min: 0, max: 100, step: 5, unit: '%',
        help: 'Turns the page amber, in books and comics.',
      },
      { key: 'dim', label: 'Dim', kind: 'number', min: 0, max: 80, step: 5, unit: '%', help: 'Darker than the screen goes by itself.' },
      {
        key: 'layout', label: 'Turning pages', kind: 'select',
        options: [['pages', 'Tap or swipe to turn pages'], ['scroll', 'Scroll down the book']],
      },
    ],
  },
  {
    title: 'Reading comics',
    group: 'reader',
    fields: [
      {
        key: 'comic_fit', label: 'Fit each page to', kind: 'select',
        options: [['screen', 'The screen'], ['width', 'The width'], ['height', 'The height']],
      },
      {
        key: 'comic_direction', label: 'Page order', kind: 'select',
        options: [['auto', 'Right to left for manga, left to right for the rest'], ['ltr', 'Always left to right'], ['rtl', 'Always right to left']],
      },
    ],
  },
];
GROUPS.forEach((g) => g.fields.forEach((f) => { f.group = g.group || 'player'; }));

// One line on what each card is for.
const ABOUT_GROUP = {
  Speed: 'How fast books play, and how the speed buttons step.',
  Buttons: 'How far rewind, skip and the double-taps jump, and what headphone buttons do.',
  'Sleep timer': 'The timer’s choices, and how gently it fades out.',
  'Your place': 'How often your place is saved while you listen, for your other devices.',
  'Reading books': 'How ebooks look in the reader.',
  'Reading comics': 'How comic pages fit, and which way they turn.',
};

// Shorter names for the saved lists, where the form's label is long.
const SHORT = {
  speed_step: 'The − and + buttons',
  remember_speed_per_book: 'Speed for each book',
  double_tap_forward_seconds: 'Double-tap right',
  double_tap_back_seconds: 'Double-tap left',
  restart_chapter_after_seconds: '“Previous chapter” restarts after',
  headphone_buttons: 'Headphones and car',
  sleep_minutes: 'Choices',
  sleep_fade_seconds: 'Fades out over',
  save_every_seconds: 'Saved every',
  comic_fit: 'Fits each page to',
};

// A saved value as the list shows it.
function shown(field, value) {
  if (value === undefined || value === null) return '–';
  if (field.kind === 'check') return value ? 'Remembered' : 'Not remembered';
  if (field.kind === 'list') return `${value.join(', ')} minutes`;
  if (field.kind === 'select') {
    const option = field.options.find(([v]) => String(v) === String(value));
    // A third entry is a shorter name for the saved list.
    return option ? option[2] || option[1] : String(value);
  }
  if (field.help === '0 turns it off.' && Number(value) === 0) return 'Off';
  if (field.unit === 's') return `${value} seconds`;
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
        return { problem: 'Sleep timer choices: write whole minutes, like 5, 10, 30.' };
      }
      player[key] = minutes;
    } else if (kind === 'number' || key === 'speed_step') {
      const n = Number(value);
      if (value === '' || Number.isNaN(n)) return { problem: `${label}: write a number.` };
      player[key] = n;
    } else {
      player[key] = value;
    }
  }
  return { changes: out };
}

function Field({ field, value, onChange, inputRef }) {
  const id = `setting-${field.key}`;
  const help = [
    field.kind === 'number' ? `${field.min} to ${field.max}${field.unit === 's' ? ' seconds' : field.unit}.` : null,
    field.help,
  ].filter(Boolean).join(' ');
  if (field.kind === 'check') {
    return (
      <label htmlFor={id} className="check">
        <input id={id} ref={inputRef} type="checkbox" className="h-5 w-5 accent-sky-500" checked={value}
          onChange={(e) => onChange(e.target.checked)} />
        <span className="text-sm">{field.label}</span>
      </label>
    );
  }
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm text-zinc-300">{field.label}</label>
      {field.kind === 'select' ? (
        <select id={id} ref={inputRef} className="field sm:max-w-xs" value={value} onChange={(e) => onChange(e.target.value)}>
          {field.options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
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
  { to: 'player', label: 'Player' },
  { to: 'reading', label: 'Reading' },
  { to: 'users', label: 'Users', admin: true },
  { to: 'connections', label: 'Connections', admin: true },
  { to: 'about', label: 'About' },
];

const tab = ({ isActive }) =>
  `shrink-0 whitespace-nowrap border-b-2 px-4 py-2 text-sm transition-colors ${
    isActive ? 'border-sky-400 text-sky-400' : 'border-transparent text-zinc-400 hover:text-zinc-100'
  }`;

export default function Settings({ user }) {
  const sections = SECTIONS.filter((s) => !s.admin || (user && user.is_admin));
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const current = sections.find((s) => pathname.startsWith(`/settings/${s.to}`))?.to || sections[0].to;
  return (
    <div className="space-y-6">
      <h1 className="sr-only">Settings</h1>
      {/* A phone gets a drop-down instead of the tabs, so nothing wraps or hides off the edge. */}
      <select className="field sm:hidden" aria-label="Settings section" value={current}
        onChange={(e) => navigate(`/settings/${e.target.value}`)}>
        {sections.map((s) => <option key={s.to} value={s.to}>{s.label}</option>)}
      </select>
      {/* The grey line is a shadow, not a border, so the chosen tab's underline sits on it. */}
      <nav aria-label="Settings sections" className="hidden overflow-x-auto shadow-[inset_0_-1px_0_var(--color-zinc-800)] sm:flex">
        {sections.map((s) => (
          <NavLink key={s.to} to={s.to} className={tab}>{s.label}</NavLink>
        ))}
      </nav>
      <Outlet />
      <p className="text-xs text-zinc-500">Bookend {version}</p>
    </div>
  );
}

// One card of amounts (Speed, Buttons…): what's saved, and Edit to change it.
// Save sends only this card's amounts.
function AmountsCard({ group, data, onSaved }) {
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
      setNotice('Saved. Your other devices use these the next time they open Bookend.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card labelledBy={id}>
      <CardHead id={id} title={group.title} onEdit={!editing && edit}>{ABOUT_GROUP[group.title]}</CardHead>
      <CardBody>
        {!editing ? (
          <SavedList label={`${group.title}, saved`}
            rows={group.fields.map((f) => [SHORT[f.key] || f.label, shown(f, data[where][f.key])])} />
        ) : (
          <form className="space-y-4" onSubmit={save} noValidate>
            {group.fields.map((field, i) => (
              <Field key={field.key} field={field} value={form[field.key]} inputRef={i === 0 ? first : undefined}
                onChange={(value) => setForm((f) => ({ ...f, [field.key]: value }))} />
            ))}
            {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="btn" disabled={busy}>Save</button>
              <button type="button" className="btn-quiet" disabled={busy} onClick={() => setEditing(false)}>Cancel</button>
            </div>
          </form>
        )}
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
      setNotice('Back to the usual amounts.');
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (!data) {
    return error ? <p role="alert" className="text-sm text-red-400">{error}</p> : <p className="text-sm text-zinc-400">Loading…</p>;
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
        <button type="button" className="btn-quiet" disabled={busy} onClick={reset}>Back to the usual amounts</button>
        <p className="text-sm text-zinc-400">Saved with your account, so every device you sign in on uses them.</p>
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
            This device keeps its own reading settings, chosen with “Just on this device” under the reader’s gear. The
            amounts below are your account’s, used on your other devices.
          </p>
          <button type="button" className="btn-quiet" onClick={() => {
            writeDeviceLooks(null);
            setDeviceLooks(null);
          }}>Use my account’s settings here too</button>
        </div>
      )}
    </AmountsSection>
  );
}

export const GUIDES_URL = 'https://wiki.mrjustin.studio/bookend';
export const ISSUES_URL = 'https://github.com/mrjustinstudio/bookend/issues';

// Settings > About: which Bookend this is, whether Audiobookshelf answers, and where to get help.
export function AboutSettings() {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/system/status')
      .then(setStatus)
      .catch((e) => setError(e.message));
  }, []);

  const abs = status && status.audiobookshelf;
  const link = 'text-sky-400 hover:underline';
  return (
    <CardGrid>
      <Card labelledBy="about-server">
        <CardHead id="about-server" title="Server"
          pill={abs && (abs.reachable ? 'Connected' : 'Not connected')} tone={abs && abs.reachable ? 'good' : 'bad'}>
          The Bookend you’re using, and the Audiobookshelf it reads your books from.
        </CardHead>
        <CardBody>
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
          {!status && !error && <p className="text-sm text-zinc-400">Checking…</p>}
          {status && (
            <SavedList label="Server, saved" rows={[
              ['Bookend', status.version],
              ['Audiobookshelf', abs.reachable ? (abs.version ? `Version ${abs.version}` : 'Connected') : 'Not reachable'],
            ]} />
          )}
          {abs && !abs.reachable && <p role="alert" className="text-sm text-red-400">{abs.error}</p>}
        </CardBody>
      </Card>
      <Card labelledBy="about-help">
        <CardHead id="about-help" title="Help">
          Guides, bug reports and what Bookend keeps. Say which version you run when you report a bug.
        </CardHead>
        <CardBody>
          <SavedList label="Help links" rows={[
            ['Guides', <a key="g" className={link} href={GUIDES_URL} target="_blank" rel="noreferrer">Install, connect apps, accounts and more</a>],
            ['Bugs and questions', <a key="i" className={link} href={ISSUES_URL} target="_blank" rel="noreferrer">Report a bug or ask a question</a>],
            ['Privacy', <a key="p" className={link} href="/privacy">What Bookend keeps, and never shares</a>],
          ]} />
        </CardBody>
      </Card>
    </CardGrid>
  );
}
