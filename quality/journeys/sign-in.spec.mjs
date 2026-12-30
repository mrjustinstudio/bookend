// Signs both made-up people in on the sign-in page, once, and keeps the
// sign-ins for the journeys (state/, which nothing uploads). What axe finds on
// the sign-in page is only written down here: sign-in-axe.spec.mjs fails on it.
import fs from 'node:fs';
import { expect, test } from '@playwright/test';
import { ADMIN, MEMBER, SIGN_IN_AXE, checkA11y, signIn } from './helpers.mjs';

test('the sign-in page, then Robin and kid sign in', async ({ browser }) => {
  fs.rmSync(SIGN_IN_AXE, { force: true });
  for (const [who, file] of [['admin', ADMIN], ['member', MEMBER]]) {
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
    if (who === 'admin') await checkA11y(page, 'the sign-in page', { writeDown: true });
    await signIn(page, who);
    await context.storageState({ path: file });
    await context.close();
  }
});
