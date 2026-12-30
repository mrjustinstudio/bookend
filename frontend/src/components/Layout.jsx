import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Link, NavLink, useLocation } from 'react-router';
import { BookendMark, CloseIcon, CollapseIcon, MenuIcon } from './icons.jsx';
import { inApp } from '../inApp.js';
import { useTitleFromHeading } from '../pageTitle.js';
import { t, tp } from '../i18n.js';

// The signed-in frame, the same in every app (Bookend, Requestarr, Arcadarr,
// Bindarr, The Vault):
// - 768 px and wider: a sidebar that collapses to a rail of icons; the choice
//   is remembered on this device. Its links sit in named sections (Library,
//   Tools), with Settings, the version and the fold button at the bottom, as
//   in Bindarr.
// - Narrower: a top bar with the app's name and a menu button that slides the
//   sidebar in over a dimmed page. It closes on the backdrop, Esc, a link or
//   its close button; focus stays inside it and the page behind doesn't scroll.

export const COLLAPSED_KEY = 'bookend.sidebar.collapsed';
const WIDE = '(min-width: 768px)';
const FOCUSABLE = 'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])';

function readCollapsed() {
  try {
    return window.localStorage.getItem(COLLAPSED_KEY) === '1';
  } catch {
    return false;
  }
}

function NavItems({ links, collapsed = false, onNavigate }) {
  return (
    <ul className="space-y-1">
      {links.map(({ to, label, icon: Icon, end, count }) => (
        <li key={to}>
          <NavLink to={to} end={end} onClick={onNavigate} title={collapsed ? t(label) : undefined}
            className={({ isActive }) =>
              `flex min-h-11 items-center gap-3 rounded-md px-3 text-sm ${collapsed ? 'justify-center' : ''} ${
                isActive ? 'bg-zinc-800 text-sky-400' : 'text-zinc-300 hover:bg-zinc-900 hover:text-zinc-50'
              }`
            }>
            <span className="relative shrink-0">
              <Icon />
              {count > 0 && collapsed && <span className="absolute -top-1 -right-1 h-2.5 w-2.5 rounded-full bg-sky-500" aria-hidden="true" />}
            </span>
            <span className={collapsed ? 'sr-only' : 'truncate'}>{t(label)}{count > 0 && collapsed ? ` (${tp(count, '{n} open', '{n} open')})` : ''}</span>
            {count > 0 && !collapsed && (
              <span className="ml-auto rounded-full bg-sky-500 px-2 text-xs font-medium text-zinc-950">
                <span aria-hidden="true">{count}</span><span className="sr-only"> {tp(count, '{n} open', '{n} open')}</span>
              </span>
            )}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

// The links in named sections. Folded to icons, a section's name is kept for
// screen readers and a thin line marks where the next one starts.
function NavSections({ sections, collapsed = false, onNavigate }) {
  return (
    <div className="space-y-4">
      {sections.map((section, i) => (
        <NavSection key={section.label || i} section={section} first={i === 0} collapsed={collapsed} onNavigate={onNavigate} />
      ))}
    </div>
  );
}

function NavSection({ section, first, collapsed, onNavigate }) {
  const id = useId();
  if (!section.label) return <NavItems links={section.links} collapsed={collapsed} onNavigate={onNavigate} />;
  return (
    <div role="group" aria-labelledby={id}>
      <p id={id} className={collapsed ? 'sr-only' : 'mb-1 px-3 text-[11px] font-semibold uppercase tracking-wider text-zinc-500'}>
        {t(section.label)}
      </p>
      {collapsed && !first && <div className="mx-2 mb-3 border-t border-zinc-800" aria-hidden="true" />}
      <NavItems links={section.links} collapsed={collapsed} onNavigate={onNavigate} />
    </div>
  );
}

// The app's mark and name, a link back to Home.
function Brand({ collapsed = false }) {
  return (
    <Link to="/" className="flex min-h-11 items-center gap-2 rounded-md text-sky-400 hover:text-sky-300" title={collapsed ? 'Bookend' : undefined}>
      <BookendMark size={28} className="h-7 w-7 shrink-0" />
      <span className={collapsed ? 'sr-only' : 'text-xl font-semibold'}>Bookend</span>
    </Link>
  );
}

function Version({ version }) {
  if (!version) return null;
  return <p className="text-[11px] text-zinc-500">Bookend {version}</p>;
}

function Drawer({ sections, settings, version, footer, onClose }) {
  const panel = useRef(null);

  useEffect(() => {
    const first = panel.current && panel.current.querySelector('[data-autofocus]');
    if (first) first.focus();
    const body = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    // On the whole page, so Esc and Tab work even if focus slipped out.
    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key !== 'Tab' || !panel.current) return;
      const items = [...panel.current.querySelectorAll(FOCUSABLE)];
      if (items.length === 0) return;
      const firstItem = items[0];
      const lastItem = items[items.length - 1];
      const inside = panel.current.contains(document.activeElement);
      if (e.shiftKey && (!inside || document.activeElement === firstItem)) {
        e.preventDefault();
        lastItem.focus();
      } else if (!e.shiftKey && (!inside || document.activeElement === lastItem)) {
        e.preventDefault();
        firstItem.focus();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = body;
    };
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-40 md:hidden">
      <div className="absolute inset-0 bg-black/60 motion-safe:animate-fade-in" onClick={onClose}
        data-testid="menu-backdrop" aria-hidden="true" />
      <div ref={panel} id="app-menu" role="dialog" aria-modal="true" aria-label={t('Menu')}
        className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col border-r border-zinc-800 bg-zinc-950 shadow-2xl motion-safe:animate-slide-in">
        <div className="flex h-14 shrink-0 items-center gap-2 border-b border-zinc-800 pl-4 pr-2">
          <Brand />
          <button type="button" className="ml-auto inline-flex h-11 w-11 items-center justify-center rounded-md text-zinc-300 hover:bg-zinc-800"
            aria-label={t('Close menu')} onClick={onClose} data-autofocus>
            <CloseIcon />
          </button>
        </div>
        <nav className="flex-1 overflow-y-auto p-2 pt-4" aria-label={t('Main')}>
          <NavSections sections={sections} onNavigate={onClose} />
        </nav>
        {(settings || footer || version) && (
          <div className="shrink-0 space-y-1 border-t border-zinc-800 p-2">
            {settings && <NavItems links={[settings]} onNavigate={onClose} />}
            {footer && footer(false, onClose)}
            <div className="px-3 pt-1"><Version version={version} /></div>
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * sections: [{ label, links: [{ to, label, icon, end, count }] }], or links
 *   alone for one section with no name.
 * settings: the link at the bottom of the sidebar (Settings).
 * version: the app's version, shown under it.
 * footer(collapsed, close): anything else under the links.
 * account: what sits at the top right of every page (the account badge).
 */
export default function Layout({ sections, links, settings, version, footer, account, children, bottom }) {
  const groups = sections || [{ links: links || [] }];
  const { pathname } = useLocation();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [open, setOpen] = useState(false);
  const menuButton = useRef(null);
  const page = useRef(null);
  useTitleFromHeading(page);

  const close = useCallback(() => {
    setOpen(false);
    if (menuButton.current) menuButton.current.focus();
  }, []);

  // A new page closes the menu.
  const [menuPath, setMenuPath] = useState(pathname);
  if (menuPath !== pathname) {
    setMenuPath(pathname);
    setOpen(false);
  }

  // Turning a tablet (or widening a window) past 768 px closes it too.
  useEffect(() => {
    if (!window.matchMedia) return undefined;
    const wide = window.matchMedia(WIDE);
    const onChange = () => wide.matches && setOpen(false);
    wide.addEventListener?.('change', onChange);
    return () => wide.removeEventListener?.('change', onChange);
  }, []);

  const toggleCollapsed = () => {
    setCollapsed((c) => {
      try {
        window.localStorage.setItem(COLLAPSED_KEY, c ? '0' : '1');
      } catch {
        // private browsing: just don't remember it
      }
      return !c;
    });
  };

  // Inside the phone apps: just the page (inApp.js).
  // Side and bottom room for the phone's rounded corners and home bar: index.css, .in-app main.
  if (inApp()) return <main ref={page} className="w-full pt-3">{children}</main>;

  return (
    <div className="min-h-dvh md:flex" style={{ '--sidebar-w': collapsed ? '4.5rem' : '14rem' }}>
      <aside aria-label={t('Sidebar')}
        className={`sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-zinc-800 bg-zinc-950 transition-[width] duration-200 md:flex ${
          collapsed ? 'w-[4.5rem]' : 'w-56'
        }`}>
        <div className={`flex h-16 shrink-0 items-center px-3 ${collapsed ? 'justify-center' : 'pl-4'}`}>
          <Brand collapsed={collapsed} />
        </div>
        <nav className="flex-1 overflow-y-auto px-3 pt-2" aria-label={t('Main')}>
          <NavSections sections={groups} collapsed={collapsed} />
        </nav>
        <div className="shrink-0 space-y-1 border-t border-zinc-800 p-3">
          {settings && <NavItems links={[settings]} collapsed={collapsed} />}
          {footer && footer(collapsed, () => {})}
          <div className={`flex items-center gap-2 ${collapsed ? 'justify-center' : 'pl-3'}`}>
            {!collapsed && <div className="min-w-0 flex-1"><Version version={version} /></div>}
            <button type="button" onClick={toggleCollapsed}
              className="inline-flex h-11 w-11 items-center justify-center rounded-md text-zinc-400 hover:bg-zinc-800 hover:text-zinc-50"
              aria-label={collapsed ? t('Expand sidebar') : t('Collapse sidebar')} title={collapsed ? t('Expand sidebar') : t('Collapse sidebar')}
              aria-expanded={!collapsed}>
              <CollapseIcon collapsed={collapsed} />
            </button>
          </div>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-zinc-800 bg-zinc-950/95 px-2 backdrop-blur-sm md:hidden">
          <button ref={menuButton} type="button" onClick={() => setOpen(true)}
            className="inline-flex h-11 w-11 items-center justify-center rounded-md text-zinc-200 hover:bg-zinc-800"
            aria-label={t('Open menu')} aria-expanded={open} aria-controls="app-menu">
            <MenuIcon />
          </button>
          <Brand />
          {account && <div className="ml-auto">{account}</div>}
        </header>
        {account && <div className="hidden h-14 items-center justify-end px-4 md:flex md:px-6 lg:px-8">{account}</div>}
        <main ref={page} className={`w-full px-4 pb-28 pt-4 md:px-6 lg:px-8 ${account ? 'md:pt-0' : 'md:pt-6'}`}>{children}</main>
      </div>

      {open && <Drawer sections={groups} settings={settings} version={version} footer={footer} onClose={close} />}
      {bottom}
    </div>
  );
}
