import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Updates, { Notes, UPDATES_CHANGED } from './pages/Updates.jsx';
import { ToastProvider } from './components/States.jsx';
import { MemoryRouter } from 'react-router';

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const key = `${init.method || 'GET'} ${url}`;
    const handler = routes[key];
    if (!handler) return reply(404, { detail: `no mock for ${key}` });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

const RELEASES = 'https://github.com/mrjustinstudio/bookend/releases';
const release = (version, extra = {}) => ({
  version, url: `${RELEASES}/tag/v${version}`, name: '', published_at: '2027-02-01T10:00:00Z',
  notes: '', current: false, newer: false, ...extra,
});
const behind = {
  enabled: true, running: '0.9.0', checked_at: 1798761600, latest: '1.1.0', newer: true, behind: 2,
  url: `${RELEASES}/tag/v1.1.0`, releases_url: RELEASES,
  releases: [
    release('1.1.0', { newer: true, notes: '## New\n- Faster **search**\n- A [guide](https://example.com) link\n\nThanks to everyone.' }),
    release('1.0.0', { newer: true }),
    release('0.9.0', { current: true, notes: 'First release.' }),
  ],
};

const show = () => render(<MemoryRouter><ToastProvider><Updates /></ToastProvider></MemoryRouter>);

describe('System > Updates', () => {
  it('lists each release with its notes, marks this one and shows how to update', async () => {
    mockFetch({ 'GET /api/admin/updates/releases': behind });
    show();
    expect(await screen.findByRole('heading', { name: 'You’re on Bookend 0.9.0' })).toBeInTheDocument();
    expect(screen.getByText('Bookend 1.1.0 is out')).toBeInTheDocument();
    const versions = screen.getByRole('list', { name: 'Versions' });
    const rows = within(versions).getAllByRole('heading', { level: 3 }).map((h) => h.textContent);
    expect(rows).toEqual(['Bookend 1.1.0', 'Bookend 1.0.0', 'Bookend 0.9.0']);
    expect(within(versions).getByText('You’re on this one').closest('li')).toHaveTextContent('Bookend 0.9.0');
    expect(within(versions).getAllByText('Newer')).toHaveLength(2);
    expect(within(versions).getByText('Faster search')).toBeInTheDocument();
    expect(within(versions).getByText('No notes for this one.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'How to update' })).toBeInTheDocument();
    expect(screen.getByText('docker compose pull')).toBeInTheDocument();
  });

  it('checks again on request and tells the System count', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/updates/releases': behind,
      'POST /api/admin/updates/check': { ...behind },
    });
    const heard = vi.fn();
    window.addEventListener(UPDATES_CHANGED, heard);
    show();
    await userEvent.click(await screen.findByRole('button', { name: 'Check now' }));
    expect(await screen.findByText('Asked GitHub.')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u, i]) => u === '/api/admin/updates/check' && i.method === 'POST')).toBe(true);
    expect(heard).toHaveBeenCalled();
    window.removeEventListener(UPDATES_CHANGED, heard);
  });

  it('says what to do when the check is off and nothing is known', async () => {
    mockFetch({
      'GET /api/admin/updates/releases': {
        enabled: false, running: '0.9.0', checked_at: null, latest: null, newer: false, behind: 0,
        url: null, releases_url: RELEASES, releases: [],
      },
    });
    show();
    expect(await screen.findByText('Turn the check on to see what each release changed.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Check now' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Turn the check on' })).toBeInTheDocument();
  });

  it('shows the error card when the page can’t load', async () => {
    mockFetch({ 'GET /api/admin/updates/releases': () => reply(500, { detail: 'Broken.' }) });
    show();
    expect(await screen.findByText(/Broken\./)).toBeInTheDocument();
  });
});

describe('release notes', () => {
  it('show headings, lists and words, never HTML from outside', () => {
    const { container } = render(<Notes text={'# Big\n<img src=x onerror=alert(1)>\n* one\n* two'} />);
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText('Big')).toBeInTheDocument();
    expect(screen.getAllByRole('listitem').map((li) => li.textContent)).toEqual(['one', 'two']);
    expect(screen.getByText('<img src=x onerror=alert(1)>')).toBeInTheDocument();
  });
});
