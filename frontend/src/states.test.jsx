import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { ApiError, OFFLINE, ONLINE } from './api.js';
import {
  ConnectionBanner, Empty, Loading, NotAllowed, NotSetUp, Problem, RetryScope, STILL_LINE, STILL_MS, TOAST_MS,
  ToastProvider, useToast,
} from './components/States.jsx';

const inRouter = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>);

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('the states kit', () => {
  it('shows placeholders at once, and says it is still working after a while', () => {
    vi.useFakeTimers();
    render(<Loading shape="books" />);
    expect(screen.getByRole('status', { name: 'Loading' })).toBeInTheDocument();
    expect(screen.getByTestId('placeholders')).toBeInTheDocument();
    expect(screen.queryByText(STILL_LINE)).not.toBeInTheDocument();
    act(() => vi.advanceTimersByTime(STILL_MS));
    expect(screen.getByText(STILL_LINE)).toBeInTheDocument();
  });

  it('shows an error as a card with Try again and the details tucked away', async () => {
    const retry = vi.fn();
    inRouter(<Problem error={new ApiError(502, "Can't reach Audiobookshelf.", '/home')} onRetry={retry} />);
    const card = screen.getByRole('alert');
    expect(card).toHaveTextContent("Can't reach Audiobookshelf.");
    expect(card).toHaveTextContent("couldn't get an answer from a server it reads from");
    expect(screen.getByText('Show details')).toBeInTheDocument();
    expect(card).toHaveTextContent('Answer 502 for /home');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it('starts the page over for Try again inside the retry scope', async () => {
    let mounts = 0;
    function Page() {
      mounts += 1;
      return <Problem error="Something broke." />;
    }
    inRouter(<RetryScope><Page /></RetryScope>);
    expect(mounts).toBe(1);
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }));
    expect(mounts).toBe(2);
  });

  it('shows "not for this profile" for a 403, never an error', () => {
    inRouter(<Problem error={new ApiError(403, "This title is above your profile's age rating.", '/items/x')} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Not for this profile');
    expect(screen.getByRole('alert')).toHaveTextContent("above your profile's age rating");
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to Home' })).toHaveAttribute('href', '/');
  });

  it('shows nothing when there is no error', () => {
    const { container } = inRouter(<Problem error={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('has empty, not set up and not allowed states', () => {
    inRouter(
      <>
        <Empty action={<button type="button">Add one</button>}>No collections yet.</Empty>
        <NotSetUp title="Comics: not set up" to="/settings/connections" button="Connect Kavita">Comics need Kavita.</NotSetUp>
        <NotAllowed title="Only admins can open Logs">Ask an admin.</NotAllowed>
      </>,
    );
    expect(screen.getByText('No collections yet.')).toBeInTheDocument();
    expect(screen.getByRole('note')).toHaveTextContent('Comics need Kavita.');
    expect(screen.getByRole('link', { name: 'Connect Kavita' })).toHaveAttribute('href', '/settings/connections');
    expect(screen.getByRole('alert')).toHaveTextContent('Only admins can open Logs');
  });

  it('shows a banner while Bookend cannot be reached, and asks again until it answers', async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(() => Promise.reject(new TypeError('Failed to fetch')));
    vi.stubGlobal('fetch', fetchMock);
    render(<ConnectionBanner />);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    act(() => window.dispatchEvent(new Event(OFFLINE)));
    expect(screen.getByRole('alert')).toHaveTextContent("Can't reach Bookend. Retrying…");
    await act(async () => vi.advanceTimersByTime(5000));
    expect(fetchMock).toHaveBeenCalledWith('/api/system/health', expect.anything());
    expect(screen.getByRole('alert')).toBeInTheDocument();
    fetchMock.mockImplementation(() => Promise.resolve({ ok: false, status: 503 }));
    await act(async () => vi.advanceTimersByTime(5000));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    act(() => window.dispatchEvent(new Event(OFFLINE)));
    act(() => window.dispatchEvent(new Event(ONLINE)));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows toasts that go after a few seconds, errors that stay, and Undo', async () => {
    vi.useFakeTimers();
    const undo = vi.fn();
    function Buttons() {
      const toast = useToast();
      return (
        <>
          <button type="button" onClick={() => toast('Saved')}>save</button>
          <button type="button" onClick={() => toast("Couldn't save.", { error: true })}>fail</button>
          <button type="button" onClick={() => toast('Removed', { undo })}>remove</button>
        </>
      );
    }
    render(<ToastProvider><Buttons /></ToastProvider>);
    act(() => screen.getByText('save').click());
    act(() => screen.getByText('fail').click());
    expect(screen.getByRole('status')).toHaveTextContent('Saved');
    expect(screen.getByRole('alert')).toHaveTextContent("Couldn't save.");
    act(() => vi.advanceTimersByTime(TOAST_MS));
    expect(screen.queryByText('Saved')).not.toBeInTheDocument();
    expect(screen.getByText("Couldn't save.")).toBeInTheDocument();
    act(() => screen.getByRole('button', { name: 'Close' }).click());
    expect(screen.queryByText("Couldn't save.")).not.toBeInTheDocument();
    act(() => screen.getByText('remove').click());
    act(() => screen.getByRole('button', { name: 'Undo' }).click());
    expect(undo).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('Removed')).not.toBeInTheDocument();
  });
});
