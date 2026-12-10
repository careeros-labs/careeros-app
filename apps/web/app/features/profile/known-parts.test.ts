import { describe, expect, it } from "vitest";

import { EMPTY_PREFERENCES } from "./preferences";
import { knownParts } from "./known-parts";

describe("knownParts", () => {
  it("knows nothing for an empty profile and gives one step each", () => {
    const parts = knownParts(EMPTY_PREFERENCES, 0);
    expect(parts).toHaveLength(5);
    expect(parts.every((p) => !p.known && p.step && p.unlocks)).toBe(true);
  });

  it("counts a part only when the person gave it", () => {
    const parts = knownParts(
      {
        ...EMPTY_PREFERENCES,
        titles: ["Data Engineer"],
        rate_floors: [{ tax_term: "c2c", amount: "65", currency: "USD", period: "hour" }],
      },
      1,
    );
    expect(parts.filter((p) => p.known).map((p) => p.id)).toEqual(["titles", "pay", "resume"]);
  });

  it("needs the consent tick before a work status counts", () => {
    const base = { ...EMPTY_PREFERENCES, work_status: "green_card" as const };
    expect(knownParts(base, 0)[0]?.known).toBe(false);
    expect(knownParts({ ...base, work_status_consent: true }, 0)[0]?.known).toBe(true);
  });
});
