import { beforeEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_GAP } from "./rates";
import { readGap, resetGap, saveGap, storedGap } from "./rate-gap";

beforeEach(() => {
  localStorage.clear();
  resetGap();
});

describe("pay estimate range", () => {
  it("reads two whole numbers from 0 to 50, lowest first", () => {
    expect(readGap("10", "30")).toEqual({ gap: { min: 10, max: 30 } });
    expect(readGap(" 0 ", "50")).toEqual({ gap: { min: 0, max: 50 } });
    expect(readGap("30", "10")).toEqual({
      error: "The first number must not be bigger than the second.",
    });
    for (const [min, max] of [
      ["-1", "20"],
      ["10", "51"],
      ["12.5", "20"],
      ["", "20"],
      ["ten", "20"],
    ]) {
      expect(readGap(min!, max!)).toEqual({ error: "Use whole numbers from 0 to 50." });
    }
  });

  it("remembers the range on this device, and Reset goes back to 15–25", () => {
    expect(storedGap()).toEqual(DEFAULT_GAP);
    saveGap({ min: 10, max: 20 });
    expect(storedGap()).toEqual({ min: 10, max: 20 });
    expect(JSON.parse(localStorage.getItem("careeros.rate-gap") ?? "")).toEqual({
      min: 10,
      max: 20,
    });
    resetGap();
    expect(storedGap()).toEqual(DEFAULT_GAP);
  });

  it("reads a saved range on start, and ignores one that is not valid", async () => {
    localStorage.setItem("careeros.rate-gap", JSON.stringify({ min: 10, max: 20 }));
    vi.resetModules();
    expect((await import("./rate-gap")).storedGap()).toEqual({ min: 10, max: 20 });

    localStorage.setItem("careeros.rate-gap", JSON.stringify({ min: 40, max: 5 }));
    vi.resetModules();
    expect((await import("./rate-gap")).storedGap()).toEqual(DEFAULT_GAP);
  });
});
