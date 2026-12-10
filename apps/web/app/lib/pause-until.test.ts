import { afterEach, describe, expect, it, vi } from "vitest";

import { pauseUntilForSevenDays } from "./pause-until";

afterEach(() => vi.useRealTimers());

describe("pauseUntilForSevenDays", () => {
  it("is today + 6: the API counts the until day itself, so that is 7 days in all", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 11, 10, 9, 0));
    expect(pauseUntilForSevenDays()).toBe("2026-12-16");
  });

  it("uses the local day, not UTC", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 11, 31, 23, 30));
    expect(pauseUntilForSevenDays()).toBe("2027-01-06");
  });
});
