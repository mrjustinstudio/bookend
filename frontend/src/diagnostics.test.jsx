import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Diagnostics } from './pages/Status.jsx';

// System > Status, Copy diagnostics (STUDIO-GAPS gap 7). Made-up report text.
const REPORT = 'Bookend diagnostics, made 2026-12-30 10:00 UTC\nNames, addresses, keys and file paths are left out.\n';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body), headers: new Headers() });
}

afterEach(() => vi.unstubAllGlobals());

describe('Copy diagnostics', () => {
  it('copies the server’s report and shows what was copied', async () => {
    vi.stubGlobal('fetch', vi.fn(() => reply(200, { text: REPORT })));
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
    render(<Diagnostics />);
    await user.click(screen.getByRole('button', { name: 'Copy diagnostics' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Copied. Paste it into your bug report.');
    expect(writeText).toHaveBeenCalledWith(REPORT);
    expect(screen.getByLabelText('Diagnostics')).toHaveValue(REPORT);
  });

  it('shows the text selected when the browser won’t copy', async () => {
    vi.stubGlobal('fetch', vi.fn(() => reply(200, { text: REPORT })));
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('not allowed'));
    render(<Diagnostics />);
    await user.click(screen.getByRole('button', { name: 'Copy diagnostics' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Your browser didn’t let Bookend copy it.');
    const box = screen.getByLabelText('Diagnostics');
    expect(box).toHaveFocus();
    expect(box.selectionStart).toBe(0);
    expect(box.selectionEnd).toBe(REPORT.length);
  });

  it('says when the server can’t make it', async () => {
    vi.stubGlobal('fetch', vi.fn(() => reply(403, { detail: 'Only admins can do that.' })));
    const user = userEvent.setup();
    render(<Diagnostics />);
    await user.click(screen.getByRole('button', { name: 'Copy diagnostics' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Only admins can do that.');
  });
});
