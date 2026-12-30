// The browser journeys of the quality checks (.github/workflows/quality.yml),
// against the throwaway copy start_copy.sh starts: the demo's made-up library
// behind the tests' stand-in Audiobookshelf.
//
// sign-in signs Robin (the admin) and kid (not an admin) in on the sign-in
// page and keeps both sign-ins in state/. The same journeys then run three
// times: light, dark, and at phone size. Every page they open is checked with
// axe (helpers.mjs). A problem axe finds fails its test but stops nothing:
// sign-in only writes its page's problems down, and its teardown, "sign-in
// axe", fails on them after every journey has run (Playwright skips every
// project that depends on one that failed).
//
// One at a time on purpose: every project shares one small database.
// No traces or videos: they would keep what was typed, passwords included.
import { defineConfig, devices } from '@playwright/test';

const journeys = { dependencies: ['sign-in'], testIgnore: /sign-in/ };

export default defineConfig({
  testDir: './journeys',
  outputDir: './results',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  timeout: 60_000,
  reporter: [['list'], ['html', { open: 'never', outputFolder: './report' }]],
  use: {
    baseURL: process.env.BOOKEND_URL || 'http://127.0.0.1:7991',
    trace: 'off',
    video: 'off',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'sign-in', testMatch: /sign-in\.spec\.mjs/, teardown: 'sign-in axe' },
    { name: 'sign-in axe', testMatch: /sign-in-axe\.spec\.mjs/ },
    { name: 'light', ...journeys, use: { ...devices['Desktop Chrome'], colorScheme: 'light' } },
    { name: 'dark', ...journeys, use: { ...devices['Desktop Chrome'], colorScheme: 'dark' } },
    { name: 'phone', ...journeys, use: { ...devices['Pixel 7'], colorScheme: 'light' } },
  ],
});
