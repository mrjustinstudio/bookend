import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf8');

describe('phones', () => {
  it("don't zoom on a double tap but can still pinch-zoom", () => {
    expect(css).toMatch(/\*\s*\{\s*touch-action:\s*manipulation;/);
    expect(css).not.toMatch(/user-scalable/);
  });

  it("don't zoom into text boxes", () => {
    expect(css).toMatch(/font-size:\s*16px/);
  });

  it('get buttons, fields, tabs and tickbox lines at least 44 px tall', () => {
    for (const name of ['field', 'btn', 'btn-quiet', 'tab', 'check']) {
      expect(css).toMatch(new RegExp(`\\.${name} \\{\\s*@apply [^;]*\\bmin-h-11\\b`));
    }
  });

  it('wrap long words instead of widening the page', () => {
    expect(css).toMatch(/overflow-wrap:\s*break-word/);
  });

  it('leave the ebook room for the player bar', () => {
    expect(css).toMatch(/body:has\(#player-bar\) \.reader-height/);
  });
});
