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

  it("shows each skill's confirmed story in STAR parts, or a visible gap", async () => {
    fake({
      ...PREP,
      star: [
        {
          skill: "Kafka",
          gap: false,
          evidence_id: "0193b0a0-0000-7000-8000-0000000000e1",
          situation: "Events arrived late.",
          action: "Built Kafka consumers.",
          result: "Events arrive in 2 seconds.",
        },
        {
          skill: "Python",
          gap: true,
          evidence_id: null,
          missing: "No confirmed story yet. Add one in Evidence.",
        },
      ],
    });
    open();
    fireEvent.click(screen.getByText("Prepare for this round"));
    fireEvent.click(screen.getByRole("button", { name: "1 hour" }));
    const list = await screen.findByRole("list", { name: "Your stories, one per skill" });
    const [kafka, python] = within(list).getAllByRole("listitem");
    expect(kafka!.textContent).toContain("Situation: Events arrived late.");
    expect(kafka!.textContent).toContain("Action: Built Kafka consumers.");
    expect(kafka!.textContent).toContain("Result: Events arrive in 2 seconds.");
    expect(within(kafka!).getByRole("link", { name: "See the story" }).getAttribute("href")).toBe(
      "/evidence#0193b0a0-0000-7000-8000-0000000000e1",
    );
    expect(python!.textContent).toContain("Gap: no confirmed story yet");
    expect(
      within(python!).getByRole("link", { name: "Add one in Evidence" }).getAttribute("href"),
    ).toBe("/evidence");
  });

  it("shows the vendor-screen card with what is not saved yet", async () => {
    fake({
      ...PREP,
      vendor_card: {
        rates: [{ tax_term: "c2c", text: "85.00 USD per hour" }],
        work_status: "Green card holder (US permanent resident)",
        start_date: null,
        location: "Dallas, TX",
        rtr: "active",
        rtr_vendor: "Apex Staffing",
        rtr_expires_on: "2027-03-01",
        missing: ["your start date (answer bank)"],
      },
    });
    open();
    fireEvent.click(screen.getByText("Prepare for this round"));
    fireEvent.click(screen.getByRole("button", { name: "30 minutes" }));
    const card = await screen.findByRole("region", { name: "Vendor screen card" });
    expect(card.textContent).toContain("C2C: 85.00 USD per hour");
    expect(card.textContent).toContain("Green card holder (US permanent resident)");
    expect(card.textContent).toContain("Dallas, TX");
    expect(card.textContent).toContain("Apex Staffing");
    expect(card.textContent).toContain("Not saved yet: your start date (answer bank)");
  });

  it("shows no vendor card when the plan has none", async () => {
    fake(PREP);
    open();
    fireEvent.click(screen.getByText("Prepare for this round"));
    fireEvent.click(screen.getByRole("button", { name: "30 minutes" }));
    await screen.findByRole("list", { name: "Your plan" });
    expect(screen.queryByRole("region", { name: "Vendor screen card" })).toBeNull();
  });
});
