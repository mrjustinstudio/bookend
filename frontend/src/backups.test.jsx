import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import Backups from './pages/Backups.jsx';
import UpdateBanner, { DISMISSED_KEY } from './components/UpdateBanner.jsx';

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

const backup = {
  name: 'bookend-2027-01-02-030405-manual.zip',
  size: 1_250_000,
  kind: 'manual',
  created: '2027-01-02T03:04:05+00:00',
  version: '0.9.0',
  schema_version: 1,
};
const daily = { ...backup, name: 'bookend-2027-01-01-030405-daily.zip', kind: 'daily', created: '2027-01-01T03:04:05+00:00' };
const listing = (backups = [backup, daily], settings = { daily: true, keep: 7 }) => ({
  backups, settings, keep_most: 30, warning: 'Contains your keys and everyone’s sign-ins: keep it private.',
});
const updates = {
  enabled: true, running: '0.9.0', checked_at: 1798761600, latest: '0.9.0', newer: false, url: null,
  releases_url: 'https://github.com/mrjustinstudio/bookend/releases',
};
const restored = {
  restored: { created: backup.created, version: '0.9.0' },
  before: { ...backup, name: 'bookend-2027-01-03-000000-before-restore.zip', kind: 'before-restore', created: '2027-01-03T00:00:00+00:00' },
  schema_version: 1,
};

const renderBackups = () => render(<MemoryRouter><Backups /></MemoryRouter>);

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe('Settings > Backups', () => {
  it('lists backups with their size and version, and says they are private', async () => {
    mockFetch({ 'GET /api/admin/backups': listing(), 'GET /api/admin/updates': updates });
    renderBackups();
    const list = await screen.findByRole('list', { name: 'Backups' });
    const rows = within(list).getAllByRole('listitem');
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent('1.3 MB · Bookend 0.9.0 · Made by hand');
    expect(rows[1]).toHaveTextContent('Daily');
    expect(screen.getByText('Contains your keys, keep private.')).toBeInTheDocument();
    const download = within(rows[0]).getByRole('link', { name: /Download the backup/ });
    expect(download).toHaveAttribute('href', `/api/admin/backups/${backup.name}`);
    expect(download).toHaveAttribute('download', backup.name);
    expect(screen.getByLabelText('Daily backup, saved')).toHaveTextContent('KeepThe newest 7');
  });

  it('names a backup made before an upgrade for the older version', async () => {
    const upgrade = {
      ...backup, name: 'bookend-2027-01-04-000000-before-upgrade.zip', kind: 'before-upgrade',
      created: '2027-01-04T00:00:00+00:00', version: '0.9.0', upgrading_to: '1.0.0',
    };
    const unknown = { ...upgrade, name: 'bookend-2027-01-03-000000-before-upgrade.zip', version: null, schema_version: 4 };
    mockFetch({ 'GET /api/admin/backups': listing([upgrade, unknown]), 'GET /api/admin/updates': updates });
    renderBackups();
    const rows = within(await screen.findByRole('list', { name: 'Backups' })).getAllByRole('listitem');
    expect(rows[0]).toHaveTextContent('Bookend 0.9.0 · Before the upgrade to 1.0.0');
    expect(rows[1]).toHaveTextContent('Database version 4 · Before the upgrade to 1.0.0');
  });

  it('backs up now', async () => {
    const fetch = mockFetch({
      'GET /api/admin/backups': listing([]),
      'POST /api/admin/backups': { made: backup, ...listing([backup]) },
      'GET /api/admin/updates': updates,
    });
    renderBackups();
    expect(await screen.findByText('No backups yet.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Back up now' }));
    expect(await screen.findByRole('list', { name: 'Backups' })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith('/api/admin/backups', expect.objectContaining({ method: 'POST' }));
  });

  it('asks before restoring, and says a fresh backup was made first', async () => {
    const fetch = mockFetch({
      'GET /api/admin/backups': listing(),
      [`POST /api/admin/backups/${backup.name}/restore`]: restored,
      'GET /api/admin/updates': updates,
    });
    renderBackups();
    const rows = within(await screen.findByRole('list', { name: 'Backups' })).getAllByRole('listitem');
    await userEvent.click(within(rows[0]).getByRole('button', { name: /Restore the backup/ }));
    const ask = screen.getByRole('alertdialog');
    expect(ask).toHaveTextContent('backs up how things are now first');
    await userEvent.click(within(ask).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalledWith(expect.stringContaining('/restore'), expect.anything());

    await userEvent.click(within(rows[0]).getByRole('button', { name: /Restore the backup/ }));
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Restore' }));
    expect(await screen.findByRole('status')).toHaveTextContent('How things were just before is kept as a backup');
    const [, init] = fetch.mock.calls.find(([url]) => url.endsWith('/restore'));
    expect(JSON.parse(init.body)).toEqual({ confirm: 'restore' });
  });

  it('deletes a backup only after asking', async () => {
    const fetch = mockFetch({
      'GET /api/admin/backups': listing(),
      [`DELETE /api/admin/backups/${backup.name}`]: listing([daily]),
      'GET /api/admin/updates': updates,
    });
    renderBackups();
    const rows = within(await screen.findByRole('list', { name: 'Backups' })).getAllByRole('listitem');
    await userEvent.click(within(rows[0]).getByRole('button', { name: /Delete the backup/ }));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('can’t be brought back');
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(within(screen.getByRole('list', { name: 'Backups' })).getAllByRole('listitem')).toHaveLength(1));
    expect(fetch).toHaveBeenCalledWith(`/api/admin/backups/${backup.name}`, expect.objectContaining({ method: 'DELETE' }));
  });

  it('restores an uploaded file after asking, and shows why a file is refused', async () => {
    let answer = reply(422, { detail: 'That isn’t a Bookend backup (it isn’t a zip file).' });
    const fetch = mockFetch({
      'GET /api/admin/backups': listing(),
      'POST /api/admin/backups-upload/restore?confirm=restore': () => answer,
      'GET /api/admin/updates': updates,
    });
    renderBackups();
    const restore = await screen.findByRole('button', { name: 'Restore this file' });
    expect(restore).toBeDisabled();
    const file = new File(['zip'], 'old.zip', { type: 'application/zip' });
    await userEvent.upload(screen.getByLabelText('Backup file (.zip)'), file);
    await userEvent.click(restore);
    await userEvent.click(within(screen.getByRole('alertdialog', { name: 'Restore old.zip?' })).getByRole('button', { name: 'Restore' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('it isn’t a zip file');
    const [, init] = fetch.mock.calls.find(([url]) => url.startsWith('/api/admin/backups-upload'));
    expect(init.body).toBe(file);

    answer = reply(200, restored);
    await userEvent.click(screen.getByRole('button', { name: 'Restore this file' }));
    await userEvent.click(screen.getByRole('button', { name: 'Restore' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Restored the backup');
  });

  it('changes the daily backup', async () => {
    const fetch = mockFetch({
      'GET /api/admin/backups': listing(),
      'PUT /api/admin/backups/settings': listing(undefined, { daily: false, keep: 3 }),
      'GET /api/admin/updates': updates,
    });
    renderBackups();
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Daily backup' }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Back up every day' }));
    const keep = screen.getByLabelText('How many daily backups to keep');
    await userEvent.clear(keep);
    await userEvent.type(keep, '3');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByLabelText('Daily backup, saved')).toHaveTextContent('Daily backupOff');
    const [, init] = fetch.mock.calls.find(([url]) => url === '/api/admin/backups/settings');
    expect(JSON.parse(init.body)).toEqual({ daily: false, keep: 3 });
  });

  it('turns the new-version check off and on', async () => {
    const fetch = mockFetch({
      'GET /api/admin/backups': listing(),
      'GET /api/admin/updates': updates,
      'PUT /api/admin/updates': (init) => reply(200, { ...updates, enabled: JSON.parse(init.body).enabled }),
    });
    renderBackups();
    expect(await screen.findByLabelText('New versions, saved')).toHaveTextContent('You have the newest (0.9.0)');
    await userEvent.click(screen.getByRole('button', { name: 'Turn the check off' }));
    expect(await screen.findByRole('button', { name: 'Turn the check on' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Check now' })).not.toBeInTheDocument();
    expect(JSON.parse(fetch.mock.calls.find(([u, i]) => u === '/api/admin/updates' && i?.method === 'PUT')[1].body))
      .toEqual({ enabled: false });
  });
});

describe('the new-version banner', () => {
  const newer = {
    ...updates, latest: '1.0.0', newer: true,
    url: 'https://github.com/mrjustinstudio/bookend/releases/tag/v1.0.0',
  };

  it('tells admins a newer Bookend is out, and hides for that version', async () => {
    mockFetch({ 'GET /api/admin/updates': newer });
    const { unmount } = render(<MemoryRouter><UpdateBanner /></MemoryRouter>);
    const banner = await screen.findByRole('status');
    expect(banner).toHaveTextContent('Bookend 1.0.0 is out. You have 0.9.0.');
    expect(within(banner).getByRole('link', { name: 'What’s new' })).toHaveAttribute('href', '/system/updates');
    await userEvent.click(within(banner).getByRole('button', { name: /Hide/ }));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    expect(window.localStorage.getItem(DISMISSED_KEY)).toBe('1.0.0');
    unmount();

    // Still hidden next time, until a newer one comes out.
    render(<MemoryRouter><UpdateBanner /></MemoryRouter>);
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('shows nothing when Bookend is up to date or the check fails', async () => {
    mockFetch({ 'GET /api/admin/updates': updates });
    const { unmount } = render(<MemoryRouter><UpdateBanner /></MemoryRouter>);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    unmount();
    mockFetch({ 'GET /api/admin/updates': () => reply(403, { detail: 'Admins only.' }) });
    render(<MemoryRouter><UpdateBanner /></MemoryRouter>);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });
});
