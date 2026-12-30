import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { PlayerSettings, ReadingSettings } from './pages/Settings.jsx';
import { PlayerProvider } from './player/PlayerContext.jsx';
import { fromServer, PLAYER_DEFAULTS } from './player/settings.js';
import { makeEngine } from './player/testing.js';

const DEFAULTS = {
  speed: 1.0,
  speed_step: 0.1,
  remember_speed_per_book: true,
  rewind_seconds: 10,
  forward_seconds: 30,
  double_tap_forward_seconds: 30,
  double_tap_back_seconds: 10,
  restart_chapter_after_seconds: 3,
  headphone_buttons: 'skip',
  sleep_minutes: [5, 10, 15, 30, 45, 60],
  sleep_fade_seconds: 30,
  save_every_seconds: 15,
};

const READER = {
  font: 'book',
  text_size: 100,
  line_spacing: 1.5,
  margins: 'medium',
  theme: 'dark',
  warmth: 0,
  dim: 0,
  layout: 'pages',
  comic_fit: 'screen',
  comic_direction: 'auto',
  comic_spread: 'auto',
};

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

// A small stand-in for Bookend's settings API that keeps what's saved.
function settingsServer(start = {}) {
  let player = { ...DEFAULTS, ...start };
  let reader = { ...READER };
  const fn = vi.fn((url, init = {}) => {
    const method = init.method || 'GET';
    const [path, query = ''] = url.split('?');
    if (path !== '/api/me/settings') return reply(404, { detail: 'Not here.' });
    if (method === 'PATCH') {
      const change = JSON.parse(init.body);
      if (change.player && change.player.rewind_seconds > 60) {
        return reply(422, { detail: 'Rewind button: Input should be less than or equal to 60' });
      }
      player = { ...player, ...change.player };
      reader = { ...reader, ...change.reader };
    } else if (method === 'DELETE') {
      const group = new URLSearchParams(query).get('group');
      if (group !== 'reader') player = { ...DEFAULTS };
      if (group !== 'player') reader = { ...READER };
    }
    return reply(200, { player, player_defaults: DEFAULTS, reader, reader_defaults: READER });
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

// Settings > Player by default; pass <ReadingSettings /> for Settings > Reading.
function renderSettings(page = <PlayerSettings />) {
  const { engine } = makeEngine();
  render(
    <MemoryRouter>
      <PlayerProvider engine={engine}>
        {page}
      </PlayerProvider>
    </MemoryRouter>,
  );
  return engine;
}

const sentBodies = (fetchMock, method) =>
  fetchMock.mock.calls.filter(([, init = {}]) => init.method === method).map(([url, init]) => ({ url, body: init.body && JSON.parse(init.body) }));

// What a card's saved list says for one name.
const value = (title, name) => {
  const list = screen.getByLabelText(`${title}, saved`);
  const term = within(list).getByText(name, { selector: 'dt' });
  return term.nextElementSibling.textContent;
};
const openCard = async (user, title) => user.click(await screen.findByRole('button', { name: `Edit ${title}` }));

describe('the Settings page', () => {
  it('shows every amount as saved, in a card for each group', async () => {
    settingsServer({ rewind_seconds: 15, headphone_buttons: 'chapter', double_tap_back_seconds: 0 });
    renderSettings();
    await screen.findByLabelText('Buttons, saved');
    expect(screen.getAllByRole('heading').map((h) => h.textContent)).toEqual(['Speed', 'Buttons', 'Sleep timer', 'Your place']);
    expect(value('Buttons', 'Rewind button')).toBe('15 seconds');
    expect(value('Buttons', 'Double-tap left')).toBe('Off');
    expect(value('Buttons', 'Headphones and car')).toBe('Change chapter');
    expect(value('Speed', 'Usual speed')).toBe('1×');
    expect(value('Speed', 'Speed for each book')).toBe('Remembered');
    expect(value('Sleep timer', 'Choices')).toBe('5, 10, 15, 30, 45, 60 minutes');
    // Nothing to type into until Edit.
    expect(screen.queryByLabelText('Rewind button')).not.toBeInTheDocument();
  });

  it('opens a card with Edit, with its first box ready to type in', async () => {
    settingsServer();
    renderSettings();
    const user = userEvent.setup();
    await openCard(user, 'Buttons');
    expect(screen.getByLabelText('Rewind button')).toHaveFocus();
    expect(screen.getByLabelText('Rewind button')).toHaveValue(10);
    expect(screen.getByLabelText('Rewind button')).toHaveAccessibleDescription('5 to 60 seconds.');
    expect(screen.getByLabelText(/Double-tap the left/)).toHaveAccessibleDescription('0 to 60 seconds. 0 turns it off.');
    // Only that card opened.
    expect(screen.queryByLabelText('Usual speed')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByLabelText('Rewind button')).not.toBeInTheDocument();
  });

  it('saves a card, and the player uses it at once', async () => {
    const fetchMock = settingsServer();
    const engine = renderSettings();
    const user = userEvent.setup();
    await openCard(user, 'Buttons');
    const rewind = screen.getByLabelText('Rewind button');
    await user.clear(rewind);
    await user.type(rewind, '20');
    await user.selectOptions(screen.getByLabelText(/Next and previous on headphones/), 'chapter');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Saved.');
    expect(value('Buttons', 'Rewind button')).toBe('20 seconds');
    const [patch] = sentBodies(fetchMock, 'PATCH');
    expect(Object.keys(patch.body)).toEqual(['player']);
    // Only this card's amounts are sent.
    expect(Object.keys(patch.body.player).sort()).toEqual([
      'double_tap_back_seconds', 'double_tap_forward_seconds', 'forward_seconds', 'headphone_buttons',
      'restart_chapter_after_seconds', 'rewind_seconds',
    ]);
    expect(patch.body.player.rewind_seconds).toBe(20);
    expect(engine.settings.rewindSeconds).toBe(20);
    expect(engine.settings.headphoneButtons).toBe('chapter');
  });

  it('leaves the headphone setting out in the phone apps, and says why', async () => {
    window.sessionStorage.setItem('bookend.inApp', '1');
    try {
      const fetchMock = settingsServer({ headphone_buttons: 'chapter' });
      renderSettings();
      const user = userEvent.setup();
      const list = await screen.findByLabelText('Buttons, saved');
      expect(within(list).queryByText('Headphones and car')).not.toBeInTheDocument();
      expect(screen.getByText(/lock screen and car show rewind and skip buttons/)).toBeInTheDocument();
      expect(screen.getByText('How far rewind, skip and the double-taps jump.')).toBeInTheDocument();
      await openCard(user, 'Buttons');
      expect(screen.queryByLabelText(/Next and previous on headphones/)).not.toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: 'Save' }));
      await screen.findByRole('status');
      const [patch] = sentBodies(fetchMock, 'PATCH');
      expect(patch.body.player).not.toHaveProperty('headphone_buttons');
    } finally {
      window.sessionStorage.removeItem('bookend.inApp');
    }
  });

  it("says what to fix when a value doesn't fit", async () => {
    settingsServer();
    renderSettings();
    const user = userEvent.setup();
    await openCard(user, 'Buttons');
    const rewind = screen.getByLabelText('Rewind button');
    await user.clear(rewind);
    await user.type(rewind, '90');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Rewind button: Input should be less than or equal to 60');
    // The form stays open to fix it.
    expect(screen.getByLabelText('Rewind button')).toHaveValue(90);
  });

  it('checks the sleep timer choices before sending them', async () => {
    const fetchMock = settingsServer();
    renderSettings();
    const user = userEvent.setup();
    await openCard(user, 'Sleep timer');
    const choices = screen.getByLabelText('Choices, in minutes');
    await user.clear(choices);
    await user.type(choices, 'ten');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(screen.getByRole('alert')).toHaveTextContent('write whole minutes');
    expect(fetchMock.mock.calls.some(([, init = {}]) => init.method === 'PATCH')).toBe(false);
    await user.clear(choices);
    await user.type(choices, '20, 5');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Saved.');
    expect(sentBodies(fetchMock, 'PATCH')[0].body.player.sleep_minutes).toEqual([20, 5]);
  });

  it('goes back to the usual amounts for this tab only', async () => {
    const fetchMock = settingsServer({ rewind_seconds: 25 });
    const engine = renderSettings();
    const user = userEvent.setup();
    await screen.findByLabelText('Buttons, saved');
    expect(value('Buttons', 'Rewind button')).toBe('25 seconds');
    await user.click(screen.getByRole('button', { name: 'Back to the usual amounts' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Back to the usual amounts.');
    expect(value('Buttons', 'Rewind button')).toBe('10 seconds');
    expect(engine.settings.rewindSeconds).toBe(10);
    expect(sentBodies(fetchMock, 'DELETE').map((c) => c.url)).toEqual(['/api/me/settings?group=player']);
  });

  it('reads every server setting into the player', () => {
    expect(fromServer(DEFAULTS)).toEqual(PLAYER_DEFAULTS);
    expect(fromServer({ unknown: 1 })).toEqual({});
  });

  it('saves how the readers look, from the Reading tab', async () => {
    const fetchMock = settingsServer();
    renderSettings(<ReadingSettings />);
    const user = userEvent.setup();
    await screen.findByLabelText('Reading books, saved');
    expect(screen.getAllByRole('heading').map((h) => h.textContent)).toEqual(['Reading books', 'Reading comics']);
    expect(screen.queryByRole('button', { name: 'Edit Buttons' })).not.toBeInTheDocument();
    await openCard(user, 'Reading books');
    await user.selectOptions(screen.getByLabelText('Theme'), 'sepia');
    const size = screen.getByLabelText('Text size');
    await user.clear(size);
    await user.type(size, '120');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Saved.');
    const [patch] = sentBodies(fetchMock, 'PATCH');
    expect(Object.keys(patch.body)).toEqual(['reader']);
    expect(patch.body.reader).toMatchObject({ theme: 'sepia', text_size: 120, line_spacing: 1.5 });
    expect(patch.body.reader).not.toHaveProperty('comic_direction');
    expect(value('Reading books', 'Theme')).toBe('Sepia');
    await openCard(user, 'Reading comics');
    await user.selectOptions(screen.getByLabelText('Page order'), 'rtl');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Always right to left')).toBeInTheDocument();
  });

  it('puts back only the reading settings from the Reading tab', async () => {
    const fetchMock = settingsServer({ rewind_seconds: 25 });
    renderSettings(<ReadingSettings />);
    const user = userEvent.setup();
    await screen.findByLabelText('Reading books, saved');
    await user.click(screen.getByRole('button', { name: 'Back to the usual amounts' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Back to the usual amounts.');
    expect(sentBodies(fetchMock, 'DELETE').map((c) => c.url)).toEqual(['/api/me/settings?group=reader']);
  });

  it('keeps number boxes only as wide as a number', async () => {
    settingsServer();
    renderSettings();
    const user = userEvent.setup();
    await openCard(user, 'Buttons');
    expect(screen.getByLabelText('Rewind button')).toHaveClass('max-w-40');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    await openCard(user, 'Sleep timer');
    expect(screen.getByLabelText('Choices, in minutes')).not.toHaveClass('max-w-40');
  });
});
