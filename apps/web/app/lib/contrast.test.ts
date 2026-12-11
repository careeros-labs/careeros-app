import { describe, expect, it } from "vitest";

import { readFileSync } from "node:fs";

const css = readFileSync("app/app.css", "utf8"); // vitest runs in apps/web: the real tokens, so a changed colour is checked at once
const root = css.slice(css.indexOf(":root {"), css.indexOf("}", css.indexOf(":root {")));

type Scheme = 0 | 1; // the first or the second value of light-dark(light, dark)

// A token is light-dark(#light, #dark) or an alias of another token: var(--other).
function token(name: string, scheme: Scheme): string {
  const value = new RegExp(`--${name}:\\s*([^;]+);`, "i").exec(root)?.[1];
  if (!value) throw new Error(`token ${name} not found in app.css`);
  const alias = /^var\(--([\w-]+)\)$/.exec(value.trim());
  if (alias) return token(alias[1]!, scheme);
  const hexes = value.match(/#[0-9a-f]{6}/gi);
  if (hexes?.length !== 2) throw new Error(`token ${name} must be light-dark(#light, #dark)`);
  return hexes[scheme]!;
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = Number.parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function ratio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

const HUES = ["blue", "peri", "lav", "plum", "rose", "coral", "honey", "slate"];

// [foreground, background, minimum ratio]: 4.5 for text, 3 for edges and the focus ring (WCAG 2.2 AA).
const PAIRS: [string, string, number][] = [
  ["ink", "page", 4.5],
  ["ink", "surface", 4.5],
  ["ink", "sidebar", 4.5],
  ["muted", "page", 4.5],
  ["muted", "surface", 4.5],
  ["muted", "soft", 4.5],
  // Job rows and list links turn bg-soft on hover: their text must stay readable then too.
  ["ink", "soft", 4.5],
  ["primary", "soft", 4.5],
  ["button-primary-border", "surface", 3],
  ["button-primary-border", "page", 3],
  ["button-secondary-fg", "button-secondary-bg", 4.5],
  ["primary", "page", 4.5],
  ["primary", "surface", 4.5],
  ["primary", "primary-soft", 4.5],
  ["focus", "page", 3],
  ["focus", "surface", 3],
  ["bar", "soft", 3],
  ["line-strong", "page", 3],
  ["line-strong", "surface", 3],
  ["line-strong", "soft", 3],
  ["ok", "ok-bg", 4.5],
  ["warn", "warn-bg", 4.5],
  ["danger", "danger-bg", 4.5],
  ["neutral", "neutral-bg", 4.5],
  ["tag-c2c", "tag-c2c-bg", 4.5],
  ["tag-w2", "tag-w2-bg", 4.5],
  ["tag-1099", "tag-1099-bg", 4.5],
  ["button-primary-fg", "button-primary-bg", 4.5],
  ["primary", "tag-c2c-bg", 4.5],
  ["stage-saved", "stage-saved-bg", 4.5],
  ["stage-applied", "stage-applied-bg", 4.5],
  ["stage-screen", "stage-screen-bg", 4.5],
  ["stage-interview", "stage-interview-bg", 4.5],
  ["stage-offer", "stage-offer-bg", 4.5],
  ["stage-saved", "surface", 4.5],
  ["stage-applied", "surface", 4.5],
  ["stage-screen", "surface", 4.5],
  ["stage-interview", "surface", 4.5],
  ["stage-offer", "surface", 4.5],
  // Each hue: its text on its tint and on a card; ordinary text on its tint (card tones, group rows).
  ...HUES.flatMap((h): [string, string, number][] => [
    [`h-${h}`, `h-${h}-bg`, 4.5],
    [`h-${h}`, "surface", 4.5],
    ["ink", `h-${h}-bg`, 4.5],
    ["muted", `h-${h}-bg`, 4.5],
  ]),
];

describe.each([
  ["light", 0],
  ["dark", 1],
] as [string, Scheme][])("colour contrast of the %s tokens in app.css", (_, scheme) => {
  it.each(PAIRS)("%s on %s is at least %s:1", (fg, bg, min) => {
    expect(ratio(token(fg, scheme), token(bg, scheme))).toBeGreaterThanOrEqual(min);
  });
});

describe("colour tokens in app.css", () => {
  it("have no green", () => {
    for (const [, hex] of root.matchAll(/(#[0-9a-f]{6})/gi) as Iterable<[string, string]>) {
      const [r, g, b] = [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16)) as [
        number,
        number,
        number,
      ];
      expect(g > r + 8 && g > b + 8, `${hex} is green`).toBe(false);
    }
  });
});
