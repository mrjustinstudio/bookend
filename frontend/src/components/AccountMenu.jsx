import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { api } from '../api.js';
import { LANGUAGE_NAMES, t, tp } from '../i18n.js';
import { LOOK_CHOICES, setLookChoice, useLook } from '../look.js';
import ConfirmDialog, { dialogOpen } from './Confirm.jsx';
import {
  AccountIcon, DarkIcon, DevicesIcon, KeysIcon, LanguageIcon, LeftIcon, LightIcon, RestartIcon, RightIcon, ShutDownIcon, SignOutIcon,
  SystemLookIcon, TvIcon,
} from './icons.jsx';
import { openShortcuts } from './Shortcuts.jsx';
import Stopping from './Stopping.jsx';

export function initial(name) {
  const first = String(name || '').trim().charAt(0);
  return first ? first.toUpperCase() : '?';
}

export function Badge({ name, big = false }) {
  return (
    <span aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center rounded-full bg-sky-500 font-bold text-zinc-950 ${
        big ? 'h-11 w-11 text-xl' : 'h-8 w-8 text-sm'
      }`}>
      {initial(name)}
    </span>
  );
}

// A limited profile wears a small label by its name, so a kid's Bookend never
// looks like an adult's (DESIGN-RULES A8.3).
export function profileLabel(user) {
  if (user?.max_rating === 'kids') return t('Kids');
  if (user?.max_rating === 'teen') return t('Teen');
  return null;
}

// The same as a whole phrase ("Kids profile"), for the menu and the badge's name.
function profileName(user) {
  if (user?.max_rating === 'kids') return t('Kids profile');
  if (user?.max_rating === 'teen') return t('Teen profile');
  return null;
}

export function ProfileLabel({ user }) {
  const label = profileLabel(user);
  if (!label) return null;
  return (
    <span className="inline-flex items-center rounded-full border border-amber-700 bg-amber-400/10 px-2 py-0.5 text-xs font-medium text-amber-300">
      {label}
    </span>
  );
}

const ENTRY = '[role="menuitem"]:not([disabled]), [role="menuitemradio"]:not([disabled])';
const ITEM = 'flex min-h-11 w-full items-center gap-2 rounded-md px-3 text-left text-sm text-zinc-200 hover:bg-zinc-800 hover:text-zinc-50 focus:bg-zinc-800 focus:outline-none';
const LINE = 'my-1 border-t border-zinc-800';
const LOOK_ICONS = { system: SystemLookIcon, light: LightIcon, dark: DarkIcon };

export const people = (n) => tp(n, '{n} person is', '{n} people are');

// The round badge with the person's initial at the top right, as in Radarr
// and the phone app (DESIGN-RULES B1.4). Its menu, in this order: My account
// (with Your devices and Link a TV), Theme, Language (its own list, saved
// with the account); Keyboard shortcuts; for admins,
// Restart (and Shut down where Bookend doesn't run in a container); Sign out.
// It closes on Esc (focus goes back to the badge), a click outside, a choice
// or a new page; the arrow keys, Home and End move between its items.
export default function AccountMenu({ user, onSignOut, onChanged }) {
  // Open only on the page it was opened on, so going anywhere closes it.
  const { pathname, hash } = useLocation();
  const here = `${pathname}${hash}`;
  const [openOn, setOpenOn] = useState(null);
  const open = openOn === here;
  const box = useRef(null);
  const button = useRef(null);
  const menu = useRef(null);
  const { choice, inApp } = useLook();
  // Admins: what Restart or Shut down needs (asked as the menu opens).
  const [life, setLife] = useState(null);
  const [asking, setAsking] = useState(null);
  const [stopping, setStopping] = useState(null);
  const [problem, setProblem] = useState(null);
  // 'main', or 'language' for the list of languages.
  const [panel, setPanel] = useState('main');
  const [saving, setSaving] = useState(false);
  const [languageProblem, setLanguageProblem] = useState(null);
  const admin = Boolean(user.is_admin);
  const current = user.language || null;

  useEffect(() => {
    if (!open) return;
    const first = menu.current && menu.current.querySelector(ENTRY);
    if (first) first.focus();
  }, [open, panel]);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => box.current && !box.current.contains(e.target) && !dialogOpen() && setOpenOn(null);
    const onKey = (e) => {
      if (e.key !== 'Escape' || dialogOpen()) return;
      setOpenOn(null);
      if (button.current) button.current.focus();
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  useEffect(() => {
    if (!open || !admin) return undefined;
    let gone = false;
    api('/system/lifecycle')
      .then((r) => !gone && setLife(r))
      .catch(() => {});
    return () => {
      gone = true;
    };
  }, [open, admin]);

  const move = (e) => {
    // Tab leaves the menu, as it does any menu, so it closes.
    if (e.key === 'Tab') {
      setOpenOn(null);
      return;
    }
    const all = [...e.currentTarget.querySelectorAll(ENTRY)];
    if (!all.length) return;
    const at = all.indexOf(document.activeElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    all[(to + all.length) % all.length].focus();
  };

  const close = () => {
    setOpenOn(null);
    if (button.current) button.current.focus();
  };
  const pickLanguage = async (code) => {
    if (saving) return;
    if (code === current) {
      close();
      return;
    }
    setSaving(true);
    setLanguageProblem(null);
    try {
      await api('/me/language', { method: 'PUT', body: { language: code } });
      close();
      if (onChanged) onChanged();
    } catch (e) {
      setLanguageProblem(e.message);
    } finally {
      setSaving(false);
    }
  };
  const ask = (kind) => {
    close();
    setProblem(null);
    setAsking(kind);
  };
  const stop = async () => {
    try {
      const r = await api(asking === 'restart' ? '/system/restart' : '/system/shutdown', { method: 'POST' });
      setStopping({ kind: asking, started: r && r.started });
      setAsking(null);
    } catch (e) {
      setProblem(e.message);
    }
  };

  const name = user.username || '';
  const profile = profileName(user);
  const playing = (life && life.playing_now) || 0;
  const playingWords = playing
    ? tp(playing, '{n} person is playing something now.', '{n} people are playing something now.')
    : t('Nobody is playing anything now.');
  const who = name || t('you');
  return (
    <div ref={box} className="relative flex items-center gap-2">
      <ProfileLabel user={user} />
      <button ref={button} type="button" onClick={() => {
        // Each time it opens, it starts on the main list.
        setPanel('main');
        setLanguageProblem(null);
        setOpenOn(open ? null : here);
      }}
        className="inline-flex h-11 w-11 items-center justify-center rounded-full hover:bg-zinc-800"
        aria-label={profile ? t('Account: {name} ({profile})', { name: who, profile }) : t('Account: {name}', { name: who })}
        aria-haspopup="menu" aria-expanded={open} aria-controls={open ? 'account-menu' : undefined}>
        <Badge name={name} />
      </button>
      {open && (
        <div className="absolute right-0 top-full z-50 mt-2 w-64 rounded-lg border border-zinc-800 bg-zinc-950 p-2 shadow-2xl">
          <div className="flex items-center gap-3 px-2 pb-2 pt-1">
            <Badge name={name} big />
            <div className="min-w-0">
              <p className="truncate font-medium" title={name}>{name}</p>
              <p className="text-xs text-zinc-500">{profile || t('Signed in')}</p>
            </div>
          </div>
          <div ref={menu} id="account-menu" role="menu" aria-label={t('Account')} onKeyDown={move}
            className="grid gap-0.5 border-t border-zinc-800 pt-1">
            {panel === 'language' ? (
              <div role="group" aria-label={t('Language')}>
                <button type="button" role="menuitem" className={ITEM} onClick={() => setPanel('main')}><LeftIcon />{t('Back')}</button>
                <div role="separator" className={LINE} />
                <button type="button" role="menuitemradio" aria-checked={!current} disabled={saving}
                  className={`${ITEM} ${!current ? 'font-medium text-zinc-50' : ''}`} onClick={() => pickLanguage(null)}>
                  {t('Same as this browser')}
                  {!current && <span className="ml-auto text-xs text-zinc-400" aria-hidden="true">✓</span>}
                </button>
                {Object.entries(LANGUAGE_NAMES).map(([code, name]) => (
                  <button key={code} type="button" role="menuitemradio" lang={code} aria-checked={current === code} disabled={saving}
                    className={`${ITEM} ${current === code ? 'font-medium text-zinc-50' : ''}`} onClick={() => pickLanguage(code)}>
                    {name}
                    {current === code && <span className="ml-auto text-xs text-zinc-400" aria-hidden="true">✓</span>}
                  </button>
                ))}
                <p role="presentation" className="px-3 pb-1 pt-2 text-xs text-zinc-500">{t('Saved with your account, so every device you sign in on uses it.')}</p>
                {languageProblem && <p role="alert" className="px-3 pb-1 text-sm text-red-400">{languageProblem}</p>}
              </div>
            ) : (
              <>
              <Link role="menuitem" className={ITEM} to="/account" onClick={() => setOpenOn(null)}><AccountIcon />{t('My account')}</Link>
              <Link role="menuitem" className={ITEM} to="/account#devices" onClick={() => setOpenOn(null)}><DevicesIcon />{t('Your devices')}</Link>
              <Link role="menuitem" className={ITEM} to="/link-tv" onClick={() => setOpenOn(null)}><TvIcon />{t('Link a TV')}</Link>
              {!inApp && (
                <div role="group" aria-label={t('Theme')}>
                  <p role="presentation" className="px-3 pb-1 pt-2 text-[11px] font-semibold tracking-wider text-zinc-500 uppercase">{t('Theme')}</p>
                  {LOOK_CHOICES.map((c) => {
                    const Icon = LOOK_ICONS[c.value];
                    return (
                      <button key={c.value} type="button" role="menuitemradio" aria-checked={choice === c.value}
                        className={`${ITEM} ${choice === c.value ? 'font-medium text-zinc-50' : ''}`}
                        onClick={() => setLookChoice(c.value)}>
                        <Icon />{c.label}
                        {choice === c.value && <span className="ml-auto text-xs text-zinc-400" aria-hidden="true">✓</span>}
                      </button>
                    );
                  })}
                </div>
              )}
                <button type="button" role="menuitem" className={ITEM} onClick={() => setPanel('language')}>
                  <LanguageIcon />{t('Language')}
                  <span className="ml-auto flex items-center gap-1 text-xs text-zinc-500">{current ? LANGUAGE_NAMES[current] : ''}<RightIcon size={16} /></span>
                </button>
              <div role="separator" className={LINE} />
              <button type="button" role="menuitem" className={ITEM} onClick={() => { close(); openShortcuts(); }}>
                <KeysIcon />{t('Keyboard shortcuts')}<span className="ml-auto text-xs text-zinc-500" aria-hidden="true">?</span>
              </button>
              {admin && life && (life.can_restart || life.can_shut_down) && (
                <>
                  <div role="separator" className={LINE} />
                  {life.can_restart && (
                    <button type="button" role="menuitem" className={ITEM} onClick={() => ask('restart')}><RestartIcon />{t('Restart')}</button>
                  )}
                  {life.can_shut_down && (
                    <button type="button" role="menuitem" className={ITEM} onClick={() => ask('shutdown')}><ShutDownIcon />{t('Shut down')}</button>
                  )}
                </>
              )}
              <div role="separator" className={LINE} />
              <button type="button" role="menuitem" className={ITEM} onClick={onSignOut}><SignOutIcon />{t('Sign out')}</button>
              </>
            )}
          </div>
        </div>
      )}
      {asking && (
        <ConfirmDialog title={asking === 'restart' ? t('Restart Bookend?') : t('Shut down Bookend?')}
          action={asking === 'restart' ? t('Restart') : t('Shut down')}
          onConfirm={stop} onCancel={() => setAsking(null)}
          more={problem && <p role="alert" className="text-sm text-red-400">{problem}</p>}>
          {asking === 'restart'
            ? `${playingWords} ${t('Bookend stops for everyone for a moment and finishes what it’s saving first. This page reloads by itself when it’s back.')}`
            : `${playingWords} ${t('Bookend stops for everyone and stays stopped until it’s started again.')}`}
        </ConfirmDialog>
      )}
      {stopping && <Stopping kind={stopping.kind} started={stopping.started} />}
    </div>
  );
}
