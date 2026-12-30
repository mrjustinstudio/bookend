// The main journeys, run once per project (light, dark, phone size), against
// the demo's made-up library (scripts/demo_server.py): signing in, a book,
// listening, a podcast, music, a comic, the ebook reader and the admin pages.
// What one run changes (a place in a book, an episode or a comic) never stops
// the next run: each journey starts from wherever the last one left off.
import { expect, test } from '@playwright/test';
import { ADMIN, HOSTILE_TITLE, MEMBER, checkA11y, hearsIt, noDialogs, signIn } from './helpers.mjs';

test.describe('kid, who is not an admin', () => {
  test.use({ storageState: MEMBER });

  test('Home, the library, a book and search', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Hi, kid');
    await expect(page).toHaveTitle('Home · Bookend');
    await checkA11y(page, 'Home');

    await page.goto('/library');
    await expect(page.getByRole('link', { name: /The Clockmaker's Orchard/ }).first()).toBeVisible();
    await checkA11y(page, 'Library');

    await page.goto('/book/demo-1');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText("The Clockmaker's Orchard");
    await expect(page).toHaveTitle("The Clockmaker's Orchard · Bookend");
    await checkA11y(page, "a book's page");

    await page.goto('/search?q=Lantern');
    await expect(page.getByRole('link', { name: /The Ninth Lantern/ }).first()).toBeVisible();
    await checkA11y(page, 'Search');
  });

  test('Collections and My account', async ({ page }) => {
    await page.goto('/collections');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Collections');
    await checkA11y(page, 'Collections');
    await page.goto('/account');
    await expect(page.getByRole('region', { name: 'Your data' })).toBeVisible();
    await checkA11y(page, 'My account');
  });

  test("a book whose name and description are HTML shows them as text and runs none of it", async ({ page }) => {
    const dialogs = noDialogs(page);
    await page.goto('/book/demo-hostile');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(HOSTILE_TITLE);
    await expect(page.getByRole('region', { name: 'Description' })).toContainText('Made up.');
    await expect(page.locator('main img[src="x"], main iframe, main script')).toHaveCount(0);
    await expect(page.locator('a[href^="javascript:"]')).toHaveCount(0);
    await page.goto('/search?q=Script%20Kitty');
    await expect(page.getByText('Script Kitty').first()).toBeVisible();
    await expect(page.locator('img[src="x"]')).toHaveCount(0);
    expect(dialogs).toEqual([]);
  });

  test('an audiobook plays, and its place is kept', async ({ page }) => {
    await page.goto('/book/demo-2');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Saltwater Letters');
    await page.getByRole('button', { name: /^(Play|Resume)$/ }).click();
    await expect(page).toHaveURL(/\/player$/);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Saltwater Letters');
    await hearsIt(page, 'Place in this chapter');
    await checkA11y(page, 'the player');
    await page.goto('/book/demo-2');
    await expect(page.getByRole('button', { name: 'Resume', exact: true })).toBeVisible();
  });

  test("an admin page says it's only for admins", async ({ page }) => {
    await page.goto('/system/status');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Only admins can open Status');
    await checkA11y(page, 'an admin page, as kid');
  });
});

test('kid signs in and out', async ({ page }) => {
  await signIn(page, 'member');
  await page.getByRole('button', { name: /^Account: / }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
});

test.describe('Robin, the admin', () => {
  test.use({ storageState: ADMIN });

  test('System > Status, Users, Connections, Problems and Comics', async ({ page }) => {
    await page.goto('/system/status');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('System');
    await expect(page.getByRole('button', { name: 'Copy diagnostics' })).toBeVisible();
    await checkA11y(page, 'System > Status');
    await page.goto('/users');
    await expect(page.getByText('kid').first()).toBeVisible();
    await checkA11y(page, 'Users');
    await page.goto('/connections');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Connections');
    await checkA11y(page, 'Connections');
    await page.goto('/problems');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Problems');
    await checkA11y(page, 'Problems');
    await page.goto('/comics');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Comics');
    await checkA11y(page, 'Comics');
  });

  test('the other admin pages', async ({ page }) => {
    const pages = [
      ['/backups', 'Backups', 'Backups'],
      ['/matching', 'Matching', 'Matching'],
      ['/chapters', 'Chapters', 'Chapters'],
      ['/ratings', 'Ratings', 'Ratings'],
      ['/logs', 'Logs', 'Logs'],
      ['/setup', 'Set up Bookend', 'Setup'],
      ['/settings', 'Settings', 'Settings'],
      ['/system/updates', 'System', 'System > Updates'],
    ];
    for (const [path, heading, where] of pages) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(heading);
      await checkA11y(page, where);
    }
  });

  test('a podcast episode plays', async ({ page }) => {
    await page.goto('/podcasts');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Podcasts');
    await checkA11y(page, 'Podcasts');
    await page.goto('/podcasts/show/item-pod-science');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Science Hour');
    await checkA11y(page, 'a podcast');
    // Play the first time; Carry on once an earlier project (light, dark, phone) left a place.
    await page.getByRole('button', { name: /^(Play|Carry on) Comets$/ }).click();
    await expect(page.getByRole('button', { name: 'Pause Comets' })).toBeVisible();
    await page.getByRole('link', { name: 'Open the player: Comets' }).click();
    await expect(page).toHaveURL(/\/player$/);
    await hearsIt(page, 'Place in this chapter');
  });

  test('a song plays', async ({ page }) => {
    await page.goto('/music');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Music');
    await expect(page.getByRole('link', { name: /^Night Garden / }).first()).toBeVisible();
    await checkA11y(page, 'Music');
    await page.goto('/music/album/al-1');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Night Garden');
    await checkA11y(page, 'an album');
    await page.getByRole('button', { name: 'Play Moth Lanterns' }).click();
    await page.getByRole('link', { name: 'Open the player: Night Garden' }).click();
    await expect(page).toHaveURL(/\/player$/);
    await hearsIt(page, 'Place in this song');
  });

  test('a comic opens in the reader and turns a page', async ({ page }) => {
    await page.goto('/comics/series/10');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('The Lamplighters');
    await checkA11y(page, 'a comic series');
    await page.getByRole('link', { name: /^#1: The Beginning/ }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('The Lamplighters – #1: The Beginning');
    // It opens where the last run left off. A wide screen shows two pages side by side
    // ("Pages 2–3 of 28"), with the cover and wide pages alone; a phone shows one ("Page 4 of 28").
    const where = page.getByText(/^Pages? \d+(–\d+)? of 28$/);
    await expect(where).toHaveCount(1);
    const [, a, b] = (await where.textContent()).match(/^Pages? (\d+)(?:–(\d+))? of 28$/);
    const from = Number(a);
    const to = Number(b || a);
    for (let n = from; n <= to; n += 1) {
      await expect(page.getByRole('img', { name: `Page ${n}`, exact: true })).toBeVisible();
    }
    await checkA11y(page, 'the comic reader');
    // The next turn starts on the page after the last one shown (back from the last page).
    if (to < 28) {
      await page.keyboard.press('ArrowRight');
      await expect(where).toHaveText(new RegExp(`^Pages? ${to + 1}(–${to + 2})? of 28$`));
    } else {
      await page.keyboard.press('ArrowLeft');
      await expect(where).toHaveText(new RegExp(`^Pages? (\\d+–)?${from - 1} of 28$`));
    }
  });

  test("an ebook's own scripts never run in the reader, its own styles show, and its outside link opens on its own", async ({ page }) => {
    const dialogs = noDialogs(page);
    // The demo's trap book (scripts/demo_server.py, hostile_epub): every try sets the title to "RAN ...".
    await page.goto('/read/demo-hostile-ebook');
    await page.waitForFunction(() => {
      const view = document.querySelector('foliate-view');
      const docs = (view && view.renderer && view.renderer.getContents && view.renderer.getContents()) || [];
      return docs.some(({ doc }) => doc.getElementById('words'));
    });
    const found = await page.evaluate(() => {
      const { doc } = document.querySelector('foliate-view').renderer.getContents()[0];
      return {
        words: doc.getElementById('words').textContent,
        scripts: doc.getElementsByTagName('script').length,
        handlers: [...doc.getElementsByTagName('*')].filter((el) => [...el.attributes].some((a) => a.name.startsWith('on'))).length,
        badLink: doc.getElementById('bad').getAttribute('href'),
        // Bookend's page rules allow no inline styles: the reader moves the
        // book's own out of the page (foliate/restyle.js), and both still show.
        styleElements: doc.getElementsByTagName('style').length,
        styleBlock: doc.defaultView.getComputedStyle(doc.getElementById('words')).borderLeftWidth,
        styleAttribute: doc.defaultView.getComputedStyle(doc.getElementById('tinted')).borderRightWidth,
      };
    });
    expect(found).toEqual({
      words: 'The words of chapter one are here.',
      scripts: 0,
      handlers: 0,
      badLink: null,
      styleElements: 0,
      styleBlock: '3px',
      styleAttribute: '5px',
    });
    const opened = page.waitForEvent('popup');
    await page.evaluate(() => document.querySelector('foliate-view').renderer.getContents()[0].doc.getElementById('outside').click());
    const popup = await opened;
    expect(popup.url()).toMatch(/^https:\/\/example\.com\/?$|^about:blank$/);
    expect(await popup.evaluate(() => window.opener)).toBeNull();
    await popup.close();
    await expect(page).not.toHaveTitle(/RAN/);
    expect(dialogs).toEqual([]);
  });
});
