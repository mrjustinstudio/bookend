import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import ConfirmDialog, { dialogOpen } from './components/Confirm.jsx';

function Asker({ onConfirm = vi.fn() }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setAsking(true)}>Delete…</button>
      {asking && (
        <ConfirmDialog title="Delete the backup from Dec 29?" action="Delete"
          onConfirm={async () => { await onConfirm(); setAsking(false); }} onCancel={() => setAsking(false)}>
          It can’t be brought back.
        </ConfirmDialog>
      )}
    </>
  );
}

afterEach(() => vi.restoreAllMocks());

describe('the confirm dialog', () => {
  it('names the action, says what happens, and starts on Cancel', async () => {
    render(<Asker />);
    await userEvent.click(screen.getByRole('button', { name: 'Delete…' }));
    const ask = screen.getByRole('alertdialog', { name: 'Delete the backup from Dec 29?' });
    expect(ask).toHaveAccessibleDescription('It can’t be brought back.');
    expect(ask).toHaveAttribute('aria-modal', 'true');
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Delete' })).toHaveClass('btn-danger');
    expect(dialogOpen()).toBe(true);
  });

  it('closes on Cancel, on Esc and on a click outside, without doing anything', async () => {
    const onConfirm = vi.fn();
    render(<Asker onConfirm={onConfirm} />);
    const user = userEvent.setup();
    const opener = screen.getByRole('button', { name: 'Delete…' });
    await user.click(opener);
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
    await user.click(opener);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    await user.click(opener);
    await user.pointer({ keys: '[MouseLeft]', target: document.querySelector('[data-confirm]') });
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(onConfirm).not.toHaveBeenCalled();
    expect(dialogOpen()).toBe(false);
  });

  it('keeps Tab inside, and waits for the action before closing', async () => {
    let finish;
    const onConfirm = vi.fn(() => new Promise((done) => { finish = done; }));
    render(<Asker onConfirm={onConfirm} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Delete…' }));
    await user.tab();
    expect(screen.getByRole('button', { name: 'Delete' })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus();
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: 'Delete' })).toBeDisabled();
    await user.keyboard('{Escape}'); // not while it's working
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();
    finish();
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
  });
});
