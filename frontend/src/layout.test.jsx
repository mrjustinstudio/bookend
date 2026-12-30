import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router';
import Layout, { COLLAPSED_KEY } from './components/Layout.jsx';
import { HomeIcon, LibraryIcon, LogsIcon, SettingsIcon } from './components/icons.jsx';
import ScrollRow from './components/ScrollRow.jsx';
import { IconButton, PlayPauseButton } from './player/controls.jsx';

const links = [
  { to: '/', label: 'Home', icon: HomeIcon, end: true },
  { to: '/library', label: 'Library', icon: LibraryIcon },
];

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

const footer = (collapsed) => (
  <button type="button" aria-label="Sign out">{collapsed ? '' : 'Sign out'}</button>
);

function renderLayout(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Layout links={links} footer={footer}><Where /></Layout>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  window.localStorage.clear();
  document.body.style.overflow = '';
});

describe('the menu on phones', () => {
  it('opens over the page and closes with Esc, giving focus back', async () => {
    const user = userEvent.setup();
    renderLayout();
    const open = screen.getByRole('button', { name: 'Open menu' });
    expect(open).toHaveAttribute('aria-expanded', 'false');

    await user.click(open);
    const menu = screen.getByRole('dialog', { name: 'Menu' });
    expect(menu).toHaveAttribute('aria-modal', 'true');
    expect(open).toHaveAttribute('aria-expanded', 'true');
    expect(within(menu).getByRole('button', { name: 'Close menu' })).toHaveFocus();
    expect(document.body.style.overflow).toBe('hidden');

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(open).toHaveFocus();
    expect(document.body.style.overflow).toBe('');
  });

  it('closes on the backdrop, the close button and a link', async () => {
    const user = userEvent.setup();
    renderLayout();
    const open = screen.getByRole('button', { name: 'Open menu' });

    await user.click(open);
    await user.click(screen.getByTestId('menu-backdrop'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(open);
    await user.click(screen.getByRole('button', { name: 'Close menu' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(open);
    await user.click(within(screen.getByRole('dialog')).getByRole('link', { name: 'Library' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/library');
  });

  it('keeps Tab inside while it is open', async () => {
    const user = userEvent.setup();
    renderLayout();
    await user.click(screen.getByRole('button', { name: 'Open menu' }));
    const menu = screen.getByRole('dialog');
    const close = within(menu).getByRole('button', { name: 'Close menu' });
    const signOut = within(menu).getByRole('button', { name: 'Sign out' });

    await user.tab();
    expect(within(menu).getByRole('link', { name: 'Home' })).toHaveFocus();
    await user.tab();
    await user.tab();
    expect(signOut).toHaveFocus();
    // Round to the top again: Bookend's name (a link home), then the close button.
    await user.tab();
    expect(within(menu).getByRole('link', { name: 'Bookend' })).toHaveFocus();
    await user.tab();
    expect(close).toHaveFocus();
    await user.tab({ shift: true });
    await user.tab({ shift: true });
    expect(signOut).toHaveFocus();
  });
});

describe('the sidebar on wider screens', () => {
  it('collapses to icons, keeps the names, and remembers it', async () => {
    const user = userEvent.setup();
    const { unmount } = renderLayout();
    const sidebar = screen.getByRole('complementary', { name: 'Sidebar' });
    const collapse = within(sidebar).getByRole('button', { name: 'Collapse sidebar' });
    expect(collapse).toHaveAttribute('aria-expanded', 'true');
    expect(within(sidebar).getByRole('link', { name: 'Library' })).not.toHaveAttribute('title');

    await user.click(collapse);
    expect(window.localStorage.getItem(COLLAPSED_KEY)).toBe('1');
    expect(within(sidebar).getByRole('button', { name: 'Expand sidebar' })).toHaveAttribute('aria-expanded', 'false');
    // Still named for screen readers, and shown as a tooltip.
    expect(within(sidebar).getByRole('link', { name: 'Library' })).toHaveAttribute('title', 'Library');

    unmount();
    renderLayout();
    const again = screen.getByRole('complementary', { name: 'Sidebar' });
    await user.click(within(again).getByRole('button', { name: 'Expand sidebar' }));
    expect(window.localStorage.getItem(COLLAPSED_KEY)).toBe('0');
    expect(within(again).getByRole('button', { name: 'Collapse sidebar' })).toBeInTheDocument();
  });
});

describe('the sidebar in sections', () => {
  const sections = [
    { label: 'Library', links },
    { label: 'Tools', links: [{ to: '/logs', label: 'Logs', icon: LogsIcon }] },
  ];
  const settings = { to: '/settings', label: 'Settings', icon: SettingsIcon };

  function renderSections(path = '/') {
    return render(
      <MemoryRouter initialEntries={[path]}>
        <Layout sections={sections} settings={settings} version="0.9.0"><Where /></Layout>
      </MemoryRouter>,
    );
  }

  it('names each section and keeps Settings and the version at the bottom', () => {
    renderSections('/settings/player');
    const sidebar = screen.getByRole('complementary', { name: 'Sidebar' });
    const library = within(sidebar).getByRole('group', { name: 'Library' });
    expect(within(library).getAllByRole('link').map((a) => a.textContent)).toEqual(['Home', 'Library']);
    const tools = within(sidebar).getByRole('group', { name: 'Tools' });
    expect(within(tools).getByRole('link', { name: 'Logs' })).toHaveAttribute('href', '/logs');
    // Settings isn't in a section; it's lit on every Settings page.
    const gear = within(sidebar).getByRole('link', { name: 'Settings' });
    expect(library).not.toContainElement(gear);
    expect(tools).not.toContainElement(gear);
    expect(gear).toHaveAttribute('aria-current', 'page');
    expect(within(sidebar).getByText('Bookend 0.9.0')).toBeInTheDocument();
    expect(within(sidebar).getByRole('link', { name: 'Bookend' })).toHaveAttribute('href', '/');
  });

  it('keeps the section names for screen readers when folded', async () => {
    const user = userEvent.setup();
    renderSections();
    const sidebar = screen.getByRole('complementary', { name: 'Sidebar' });
    await user.click(within(sidebar).getByRole('button', { name: 'Collapse sidebar' }));
    expect(within(sidebar).getByRole('group', { name: 'Tools' })).toBeInTheDocument();
    expect(within(sidebar).getByText('Tools')).toHaveClass('sr-only');
    expect(within(sidebar).getByRole('link', { name: 'Settings' })).toHaveAttribute('title', 'Settings');
    expect(within(sidebar).queryByText('Bookend 0.9.0')).not.toBeInTheDocument();
  });

  it('shows the same sections, Settings and version in the phone menu', async () => {
    const user = userEvent.setup();
    renderSections();
    await user.click(screen.getByRole('button', { name: 'Open menu' }));
    const menu = screen.getByRole('dialog', { name: 'Menu' });
    expect(within(menu).getByRole('group', { name: 'Library' })).toBeInTheDocument();
    expect(within(menu).getByRole('group', { name: 'Tools' })).toBeInTheDocument();
    expect(within(menu).getByText('Bookend 0.9.0')).toBeInTheDocument();
    await user.click(within(menu).getByRole('link', { name: 'Settings' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/settings');
  });
});

describe('rows of covers', () => {
  it('show arrows while there is more to see, and scroll most of a row', async () => {
    const proto = window.HTMLDivElement.prototype;
    Object.defineProperty(proto, 'scrollWidth', { configurable: true, get: () => 1000 });
    Object.defineProperty(proto, 'clientWidth', { configurable: true, get: () => 300 });
    const scrollBy = vi.fn();
    proto.scrollBy = scrollBy;
    try {
      render(<ScrollRow label="Continue Listening"><div>a book</div></ScrollRow>);
      expect(screen.queryByRole('button', { name: 'Scroll Continue Listening left' })).not.toBeInTheDocument();
      await userEvent.setup().click(screen.getByRole('button', { name: 'Scroll Continue Listening right' }));
      expect(scrollBy).toHaveBeenCalledWith({ left: 240, behavior: 'smooth' });
    } finally {
      delete proto.scrollWidth;
      delete proto.clientWidth;
      delete proto.scrollBy;
    }
  });
});

describe('tap targets', () => {
  it('are at least 44 px for the player buttons', () => {
    render(
      <>
        <IconButton label="Rewind" onClick={() => {}}>R</IconButton>
        <PlayPauseButton playing={false} onClick={() => {}} />
      </>,
    );
    for (const name of ['Rewind', 'Play']) {
      const button = screen.getByRole('button', { name });
      expect(button.className).toMatch(/\bmin-h-11\b/);
      expect(button.className).toMatch(/\bmin-w-11\b/);
    }
  });
});

describe('the tab title', () => {
  it("follows the page's top heading, and says Bookend without one", async () => {
    const { titleFor } = await import('./pageTitle.js');
    const root = document.createElement('main');
    expect(titleFor(root)).toBe('Bookend');
    root.innerHTML = '<h1>Collections</h1><h2>Mine</h2>';
    expect(titleFor(root)).toBe('Collections · Bookend');
    root.innerHTML = '<h1 data-title="Home">Hi, reader</h1>';
    expect(titleFor(root)).toBe('Home · Bookend');
  });
});
