import type { RoundClashOut } from "@careeros/api-client";
import { screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { makeRound } from "../../mocks/rounds";
import { renderScreens } from "../../mocks/test-server";
import { RoundSummary } from "./round-summary";

// Fictional rounds and jobs for the tests only.
const JOB = {
  id: "0193b0a0-0000-7000-8000-0000000000f1",
  title: "Data Engineer",
  company_name: "Example Bank",
  workplace: null,
};
const NEXT: RoundClashOut = {
  id: "0193b0a0-0000-7000-8000-0000000000e9",
  application_id: "0193b0a0-0000-7000-8000-0000000000f2",
  round_type: "hr_final",
  starts_at: "2027-03-16T16:00:00Z",
  ends_at: null,
  job: { ...JOB, id: "0193b0a0-0000-7000-8000-0000000000f2", company_name: "Lina Labs" },
};

function show(round = makeRound()) {
  renderScreens({ "/": () => <RoundSummary round={round} job={JOB} /> }, "/");
}

// The rounds here are on fixed days; the clock stands before them so they stay "ahead".
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date("2027-01-01T12:00:00Z"));
});
afterEach(() => vi.useRealTimers());

describe("Rounds too close together", () => {
  it("says to leave time between calls, with the Time clash badge", () => {
    show(makeRound({ too_close: [NEXT] }));
    expect(screen.getByText("Time clash")).toBeTruthy();
    expect(screen.getByText(/^Less than 30 minutes from/).textContent).toMatch(
      /^Less than 30 minutes from HR final · Lina Labs at .+: leave time between the calls\.$/,
    );
  });

  it("shows no warning on a round that is over", () => {
    show(
      makeRound({
        starts_at: "2020-01-07T15:00:00Z",
        ends_at: "2020-01-07T16:00:00Z",
        clashes: [NEXT],
        too_close: [NEXT],
      }),
    );
    expect(screen.queryByText("Time clash")).toBeNull();
    expect(screen.queryByText(/Clashes with|Less than 30 minutes/)).toBeNull();
  });
});
