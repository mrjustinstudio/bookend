// Search as you type (DESIGN-RULES C6): about 300 ms after typing pauses,
// from 2 letters; Enter at once; fewer than 2 letters takes the answer away.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { PAUSE_MS, useTypeToSearch } from './components/Searching.jsx';

function Box({ start, clear }) {
  const [q, setQ] = useState('');
  const typing = useTypeToSearch(start, clear);
  return (
    <form onSubmit={(e) => { e.preventDefault(); typing.now(q); }}>
      <input aria-label="Find" value={q} onChange={(e) => { setQ(e.target.value); typing.typed(e.target.value); }} />
    </form>
  );
}

const type = (value) => fireEvent.change(screen.getByLabelText('Find'), { target: { value } });
const wait = (ms) => act(() => { vi.advanceTimersByTime(ms); });

describe('search as you type', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('searches once typing pauses, for the newest words only', () => {
    const start = vi.fn();
    render(<Box start={start} clear={() => {}} />);
    type('du');
    wait(PAUSE_MS - 50);
    type('dun');
    wait(PAUSE_MS - 50);
    type('dune');
    expect(start).not.toHaveBeenCalled();
    wait(PAUSE_MS);
    expect(start.mock.calls).toEqual([['dune', { least: 0 }]]);
  });

  it('doesn’t search the same words twice for a space or capitals', () => {
    const start = vi.fn();
    render(<Box start={start} clear={() => {}} />);
    type('dune');
    wait(PAUSE_MS);
    type('Dune  ');
    wait(PAUSE_MS);
    expect(start).toHaveBeenCalledTimes(1);
  });

  it('waits for 2 letters, and fewer takes the answer away', () => {
    const start = vi.fn();
    const clear = vi.fn();
    render(<Box start={start} clear={clear} />);
    type('d');
    wait(PAUSE_MS);
    expect(start).not.toHaveBeenCalled();
    expect(clear).not.toHaveBeenCalled(); // nothing to take away yet
    type('du');
    wait(PAUSE_MS);
    type('d');
    expect(clear).toHaveBeenCalledTimes(1);
    // Typing it again searches again.
    type('du');
    wait(PAUSE_MS);
    expect(start).toHaveBeenCalledTimes(2);
  });

  it('searches at once on Enter, also for one letter and for the same words again', () => {
    const start = vi.fn();
    render(<Box start={start} clear={() => {}} />);
    type('v');
    fireEvent.submit(screen.getByLabelText('Find'));
    expect(start.mock.calls).toEqual([['v', {}]]);
    type('dune');
    fireEvent.submit(screen.getByLabelText('Find'));
    fireEvent.submit(screen.getByLabelText('Find'));
    wait(PAUSE_MS); // the typing's own search was replaced by Enter's
    expect(start.mock.calls.map(([w]) => w)).toEqual(['v', 'dune', 'dune']);
  });
});
