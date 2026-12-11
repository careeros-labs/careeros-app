import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// CO-UX-15: an automated value shows a word, never "87% sure" or "92% confident".
const RAW = /\d+\s?%\s*(sure|confiden)/i;
// A statistical range around a counted rate, not the confidence of an automated value.
const RANGE_ONLY = ["features/insights/weekly-review.tsx"];

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === "mocks" ? [] : sources(path);
    return /\.tsx?$/.test(name) && !/\.test\./.test(name) ? [path] : [];
  });
}

describe("no raw confidence percent in the web app", () => {
  it("shows words, not percents of sureness", () => {
    const root = join(__dirname, "..");
    const bad = sources(root).filter(
      (p) => RAW.test(readFileSync(p, "utf8")) && !RANGE_ONLY.some((ok) => p.endsWith(ok)),
    );
    expect(bad).toEqual([]);
  });
  it("the check itself catches the wording", () => {
    expect(RAW.test("We are 87% sure")).toBe(true);
    expect(RAW.test("92 % confident")).toBe(true);
    expect(RAW.test("Sure")).toBe(false);
  });
});
