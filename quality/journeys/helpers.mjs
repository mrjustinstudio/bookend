import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import AxeBuilder from '@axe-core/playwright';
import { expect } from '@playwright/test';

const STATE = fileURLToPath(new URL('../state/', import.meta.url));
fs.mkdirSync(STATE, { recursive: true });
export const ADMIN = `${STATE}admin.json`;
export const MEMBER = `${STATE}member.json`;

// The stand-in Audiobookshelf's made-up people (backend/tests/fake_abs.py).
export const PEOPLE = {
  admin: { username: 'Robin', password: 'root password 1' },
  member: { username: 'kid', password: 'kid password 1' },
};

// The demo's book whose title is HTML (scripts/demo_server.py, BOOKEND_DEMO_HOSTILE).
export const HOSTILE_TITLE = '<img src=x onerror="alert(1)"> Script Kitty';

export async function signIn(page, who) {
  await page.goto('/');
  await page.getByLabel('User name').fill(PEOPLE[who].username);
  await page.getByLabel('Password', { exact: true }).fill(PEOPLE[who].password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('button', { name: /^Account: / })).toBeVisible();
}

// What axe found on the sign-in page: sign-in only writes it down, so the
// journeys that need its sign-ins still run, and sign-in-axe.spec.mjs
// (sign-in's teardown, after every journey) fails on it.
export const SIGN_IN_AXE = `${STATE}sign-in-axe.json`;

// WCAG 2.2 A and AA, plus axe's own best practices, on the page as it is now.
// Nothing is turned off: a rule that's wrong for a page is fixed in the page.
// A problem fails the test but doesn't stop it, so the rest of the journey
// is still checked. With { writeDown: true } it is only written down.
export async function checkA11y(page, where, { writeDown = false } = {}) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'])
    .analyze();
  const found = results.violations.map(
    (v) => `${v.id} (${v.impact}): ${v.help} at ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`,
  );
  if (writeDown) {
    const all = fs.existsSync(SIGN_IN_AXE) ? JSON.parse(fs.readFileSync(SIGN_IN_AXE, 'utf8')) : {};
    all[where] = found;
    fs.writeFileSync(SIGN_IN_AXE, JSON.stringify(all));
    return;
  }
  expect.soft(found, `axe found problems on ${where}`).toEqual([]);
}

// The player plays for a moment: Pause shows, the place on the slider moves
// on, and Pause stops it. The demo's audio is three minutes of silence
// (scripts/demo_server.py), so a few seconds never reach its end.
export async function hearsIt(page, slider) {
  const pause = page.getByRole('button', { name: 'Pause', exact: true });
  await expect(pause).toBeVisible();
  const place = page.getByRole('slider', { name: slider });
  const start = Number(await place.inputValue());
  await expect.poll(async () => Number(await place.inputValue()), { timeout: 15_000 }).toBeGreaterThan(start);
  await pause.click();
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeVisible();
}

// Fails the test if the page opens any dialog (alert, confirm) by itself.
export function noDialogs(page) {
  const seen = [];
  page.on('dialog', (d) => {
    seen.push(d.message());
    d.dismiss().catch(() => {});
  });
  return seen;
}
