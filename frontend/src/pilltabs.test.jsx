import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { PillTab, PillTabs } from './components/PillTabs.jsx';

describe('pill tabs', () => {
  it('mark the chosen one the same way on every page', () => {
    render(
      <MemoryRouter initialEntries={['/music/artists']}>
        <PillTabs label="Music">
          <PillTab to="/music" end>Albums</PillTab>
          <PillTab to="/music/artists">Artists</PillTab>
        </PillTabs>
      </MemoryRouter>,
    );
    const nav = within(screen.getByRole('navigation', { name: 'Music' }));
    const chosen = nav.getByRole('link', { name: 'Artists' });
    const other = nav.getByRole('link', { name: 'Albums' });
    expect(chosen).toHaveAttribute('aria-current', 'page');
    expect(other).not.toHaveAttribute('aria-current');
    // The chosen pill: grey background and the accent colour.
    expect(chosen.className).toContain('bg-zinc-800');
    expect(chosen.className).toContain('text-sky-400');
    expect(other.className).not.toContain('text-sky-400');
  });
});
