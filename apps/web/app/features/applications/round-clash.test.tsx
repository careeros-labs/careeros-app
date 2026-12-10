import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { makeRound } from "../../mocks/rounds";
import { renderScreens } from "../../mocks/test-server";
import { RoundSummary } from "./round-summary";

// Fictional rounds and job for the tests only.
const JOB = {
  id: "0193b0a0-0000-7000-8000-0000000000f1",
  title: "Data Engineer",
  company_name: "Example Bank",
  workplace: null,
};

function show(round = makeRound()) {
  renderScreens({ "/": () => <RoundSummary round={round} job={JOB} /> }, "/");
}

describe("Round time clash", () => {
  it("warns which round clashes and how, and never blocks", () => {
    show(
      makeRound({
        clashes: [
          {
            round_id: "0193b0a0-0000-7000-8000-0000000000e9",
            job_title: "Java Developer",
            starts_at: "2027-03-16T15:30:00Z",
            ends_at: null,
            other_tz: "America/New_York",
            kind: "overlap",
          },
        ],
      }),
    );
    expect(screen.getByText("Time clash")).toBeTruthy();
    expect(screen.getByText(/Overlaps Java Developer at Tue, Mar 16/)).toBeTruthy();
  });

  it("shows no badge when nothing clashes", () => {
    show(makeRound({ clashes: [] }));
    expect(screen.queryByText("Time clash")).toBeNull();
  });
});
