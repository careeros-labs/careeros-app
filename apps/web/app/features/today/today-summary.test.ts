import { describe, expect, it } from "vitest";

import { makeInterview, makeToday, makeTodayApplication } from "../../mocks/today";
import { summarise } from "./today-summary";

describe("summarise", () => {
  it("says nothing when there is nothing", () => {
    expect(summarise(makeToday())).toEqual({ facts: [], next: null });
  });

  it("uses only real counts and leaves out zeros", () => {
    const today = makeToday({
      follow_ups_due: [makeTodayApplication({ company_name: "Apex" })],
      interviews_soon: [
        makeInterview({ starts_at: "2026-12-17T15:00:00Z" }),
        makeInterview({ starts_at: "2026-12-18T15:00:00Z" }),
      ],
    });
    const s = summarise(today);
    expect(s.facts).toEqual([
      { text: "2 interviews in the next 7 days", own: true },
      { text: "1 follow-up due", own: true },
    ]);
    expect(s.next).toBe("Start with Apex: send the follow-up.");
  });

  it("shows at most 3 facts and points to the interview when there is no follow-up", () => {
    const today = makeToday({ interviews_soon: [makeInterview()] });
    const s = summarise({
      ...today,
      counts: { ...today.counts, new_matches: 14, maybe_ghosted: 2 },
    });
    expect(s.facts.length).toBeLessThanOrEqual(3);
    expect(s.facts.map((f) => [f.text, f.own])).toEqual([
      ["1 interview in the next 7 days", true],
      ["14 new jobs that fit you", false],
    ]);
    expect(s.next).toMatch(/^Get ready for /);
  });
});
