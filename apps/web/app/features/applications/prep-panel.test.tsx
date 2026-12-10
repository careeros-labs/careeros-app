import type { CaseStudyOut, PrepOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { makeRound } from "../../mocks/rounds";
import { renderScreens, server } from "../../mocks/test-server";
import { PrepPanel } from "./prep-panel";

// Fictional plan, skills, story and notes for the tests only.
const STUDY: CaseStudyOut = {
  id: "0193b0a0-0000-7000-8000-0000000000c1",
  title: "Faster events",
  problem: "Events arrived late.",
  approach: null,
  built: "Built Kafka consumers.",
  result: "Events arrive in 2 seconds.",
  learned: null,
  evidence_ids: ["0193b0a0-0000-7000-8000-0000000000e1"],
  sources_missing: 0,
  version: 1,
  created_at: "2026-12-09T12:00:00Z",
  updated_at: "2026-12-09T12:00:00Z",
};

const PREP: PrepOut = {
  minutes: 60,
  hidden: false,
  steps: [
    { minutes: 50, step: "Go through the likely questions", detail: "One real example each." },
    { minutes: 10, step: "Logistics", detail: "Check the link." },
  ],
  ask_them: ["What would I work on in the first month?"],
  skills: [
    { skill: "Python", level: "mentioned" },
    { skill: "Kafka", level: "proven" },
  ],
  stories: [{ case_study_id: STUDY.id, title: "Faster events", skills: ["Kafka"] }],
  say_for: "long",
  notes: ["Recruiter said the team uses Kafka a lot."],
  asked_before: [
    {
      question: "How do you size Kafka partitions?",
      // 20 Nov, 10 am in New York: the same day in any US zone the test runs in.
      asked_at: "2026-11-20T15:00:00Z",
      round_type: "client_technical",
      job_title: "Data Engineer",
    },
  ],
};

function fake(prep: PrepOut) {
  const asked: (string | null)[] = [];
  server.use(
    http.get("/api/v1/rounds/:id/prep", ({ request }) => {
      asked.push(new URL(request.url).searchParams.get("minutes"));
      return HttpResponse.json(prep);
    }),
    http.get("/api/v1/case-studies", () => HttpResponse.json({ items: [STUDY] })),
  );
  return asked;
}

function open(startsAt = "2027-03-16T15:00:00Z") {
  const round = makeRound({ starts_at: startsAt });
  return renderScreens({ "/": () => <PrepPanel round={round} /> }, "/");
}

// The rounds here are on fixed days; the clock stands before them so they stay "ahead".
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date("2027-01-01T12:00:00Z"));
});
afterEach(() => vi.useRealTimers());

describe("Prep by available time", () => {
  it("asks for the time first, then shows the plan from the person's records", async () => {
    const asked = fake(PREP);
    open();
    fireEvent.click(screen.getByText("Prepare for this round"));
    expect(asked).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "1 hour" }));
    const plan = await screen.findByRole("list", { name: "Your plan" });
    expect(asked).toEqual(["60"]);
    expect(within(plan).getAllByRole("listitem")[0]!.textContent).toBe(
      "50 min · Go through the likely questions. One real example each.",
    );
    expect(
      within(screen.getByRole("list", { name: "Skills the job names" }))
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      "Python: no confirmed story yet: answer honestly",
      "Kafka: a confirmed story proves it",
    ]);
    const say = screen.getByRole("list", { name: "Say it out loud in 2 minutes" });
    await waitFor(() => expect(say.textContent).toContain("Built Kafka consumers."));
    expect(
      within(screen.getByRole("list", { name: "Your notes" })).getByText(
        "Recruiter said the team uses Kafka a lot.",
      ),
    ).toBeTruthy();
    expect(screen.getByText("What would I work on in the first month?")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Asked before at this company" }).textContent).toBe(
      "How do you size Kafka partitions? (Nov 20, 2026, Client technical, Data Engineer)",
    );
  });

  it("says the plan is hidden while the interview is on", async () => {
    fake({ ...PREP, hidden: true, steps: [], ask_them: [], skills: [], stories: [], notes: [] });
    open();
    fireEvent.click(screen.getByText("Prepare for this round"));
    fireEvent.click(screen.getByRole("button", { name: "30 minutes" }));
    expect(await screen.findByText("Prep is hidden while the interview is on.")).toBeTruthy();
  });

  it("is not offered for a round that has started", () => {
    fake(PREP);
    open("2020-01-01T10:00:00Z");
    expect(screen.queryByText("Prepare for this round")).toBeNull();
  });
});
