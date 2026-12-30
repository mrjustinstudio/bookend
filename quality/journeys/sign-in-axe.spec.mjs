// sign-in's teardown: what axe found on the sign-in page. It runs after every
// journey, so a problem there fails the check without stopping the journeys
// that need sign-in's sign-ins.
import fs from 'node:fs';
import { expect, test } from '@playwright/test';
import { SIGN_IN_AXE } from './helpers.mjs';

test('axe found nothing on the sign-in page', () => {
  expect(fs.existsSync(SIGN_IN_AXE), 'sign-in checked its page').toBe(true);
  const found = JSON.parse(fs.readFileSync(SIGN_IN_AXE, 'utf8'));
  expect(Object.keys(found)).toEqual(['the sign-in page']);
  for (const [where, problems] of Object.entries(found)) {
    expect.soft(problems, `axe found problems on ${where}`).toEqual([]);
  }
});
