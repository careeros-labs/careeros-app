import type { MeOut, TodayOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob } from "../mocks/jobs";
import { PREFERENCES, PROFILE } from "../mocks/profile";
import { NO_MAILBOX, renderScreens, server } from "../mocks/test-server";
import { makeInterview, makeToday, makeTodayApplication } from "../mocks/today";
import Today from "./today";

function job(n: number) {
  return makeJob({
    id: `0193b0a0-0000-7000-8000-00000000b00${n}`,
    title: `Job ${n}`,
    fit: { score: 90 - n, label: "excellent", reasons: [] },
  });
}

/** The API answers; each part can be swapped. Returns how often Today was asked. */
function api({
  profiles = [PROFILE],
  today = makeToday(),
  todayStatus = 200,
  kept = [{ key: "applications", label: "applications", count: 3 }],
} = {}) {
  const asked = { today: 0 };
  server.use(
    http.get("/api/v1/me/data-counts", () => HttpResponse.json({ items: kept })),
    http.get("/api/v1/profiles", () => HttpResponse.json(profiles)),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    http.get("/api/v1/today", () => {
      asked.today += 1;
      return todayStatus === 200
        ? HttpResponse.json<TodayOut>(today)
        : HttpResponse.json({ error: { code: "x", message: "" } }, { status: todayStatus });
    }),
  );
  return asked;
}

function withFlags(flags: MeOut["flags"]) {
  server.use(
    http.get("/api/v1/me", () =>
      HttpResponse.json<MeOut>({
        id: "0193b0a0-0000-7000-8000-000000000001",
        email: "ravi@example.com",
        name: "Ravi",
        role: "member",
        workspace_id: "0193b0a0-0000-7000-8000-000000000002",
        flags,
        needs_acceptance: false,
      }),
    ),
  );
}

function open() {
  return renderScreens({ "/": Today }, "/");
}

const BLOCKS = ["Waiting on you", "Best new jobs for you", "Coming up"];

describe("Today", () => {
  it("shows each follow-up once: the plan does not offer it again, and the plan is folded", async () => {
    api({ today: makeToday({ follow_ups_due: [makeTodayApplication({ company_name: "Apex" })] }) });
    open();

    await screen.findByRole("region", { name: "Waiting on you" });
    expect(screen.queryByRole("list", { name: "Ideas from Today" })).toBeNull();
    const fold = screen.getByText("Plan your week").closest("details");
    expect(fold?.open).toBe(false);
    expect(fold?.textContent).toContain("Your plan");
  });

  it("opens with one sentence of real counts and the next step", async () => {
    api({ today: makeToday({ follow_ups_due: [makeTodayApplication({ company_name: "Apex" })] }) });
    open();

    const line = await screen.findByRole("region", { name: "Today in one line" });
    expect(line.textContent).toContain("1 follow-up due.");
    expect(line.textContent).toContain("Start with Apex: send the follow-up.");
    expect(line.textContent).toContain("Sure: counted from your own records");
    expect(line.textContent).not.toContain("Fairly sure");
  });

  it("calls new jobs Fairly sure, not Sure", async () => {
    api({ today: makeToday({ new_matches: [job(1)] }) });
    open();

    const line = await screen.findByRole("region", { name: "Today in one line" });
    expect(line.textContent).toContain("Fairly sure: new jobs are our reading of public postings.");
    expect(line.textContent).not.toContain("Sure: counted");
  });

  it("keeps the #legal-reconfirm anchor other pages link to", async () => {
    api({ today: { ...makeToday(), legal_reconfirm: { items: ["Work authorization"] } } });
    open();

    const heading = await screen.findByRole("heading", { name: "Are these still true?" });
    expect(heading.id).toBe("legal-reconfirm");
  });

  it("shows one calm H-1B grace line only when the clock exists", async () => {
    api();
    server.use(
      http.get("/api/v1/me/status", () =>
        HttpResponse.json({
          clocks: [],
          checked: "2026-12-09",
          rules_may_have_changed: false,
          note: "n",
          h1b_grace: {
            last_work_day: "2026-12-01",
            i94_end: null,
            ends_on: "2026-12-31",
            total_days: 60,
            days_used: 45,
            days_left: 15,
            ended: false,
            note: "n",
            source: "s",
          },
        }),
      ),
    );
    open();

    const link = await screen.findByRole("link", { name: "H-1B grace: 15 of 60 days left" });
    expect(link.getAttribute("href")).toBe("/me/status");
    expect(link.parentElement?.textContent).toContain("· estimate");
    expect(link.parentElement?.querySelector(".text-danger")).toBeNull();
  });

  it("asks a new user to finish setting up", async () => {
    api({ profiles: [] });
    open();

    const setup = await screen.findByRole("region", { name: "Finish setting up" });
    expect(within(setup).getByRole("link").getAttribute("href")).toBe("/me");
    expect(screen.queryByText("You're done for today.")).toBeNull();
  });

  it("still asks to finish setting up when only the work status is saved", async () => {
    api();
    const onlyWorkStatus = {
      titles: [],
      places: [],
      workplace: null,
      employment_types: [],
      tax_terms: [],
      rate_floors: [],
      skills: [],
      work_status: "green_card",
      work_status_consent: true,
    };
    server.use(
      http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () =>
        HttpResponse.json(onlyWorkStatus),
      ),
    );
    open();

    expect(await screen.findByRole("region", { name: "Finish setting up" })).toBeTruthy();
  });

  it("shows the best new jobs in the order the API ranked them, each with Save", async () => {
    api({ today: makeToday({ new_matches: [job(3), job(1), job(2)] }) });
    open();

    const block = await screen.findByRole("region", { name: "Best new jobs for you" });
    const list = await within(block).findByRole("list", { name: "New jobs" });
    const titles = [...list.children].map((li) => li.querySelector("bdi")?.textContent);
    expect(titles).toEqual(["Job 3", "Job 1", "Job 2"]);
    expect(within(block).getAllByRole("button", { name: /^Save Job/ })).toHaveLength(3);
  });

  it("lists follow-ups, then saved jobs not applied to, each with its next step", async () => {
    api({
      today: makeToday({
        follow_ups_due: [makeTodayApplication()],
        saved_not_applied: [
          makeTodayApplication({
            id: "0193b0a0-0000-7000-8000-0000000000f3",
            job_id: "0193b0a0-0000-7000-8000-00000000a003",
            job_title: "ML Engineer",
            company_name: "Example Bank",
            stage: "saved",
            next_step: "Apply to Example Bank, or remove it if it no longer fits.",
          }),
        ],
      }),
    });
    open();

    const block = await screen.findByRole("region", { name: "Waiting on you" });
    const items = await within(block).findAllByRole("listitem");
    expect(items.map((li) => within(li).getByRole("link").textContent)).toEqual([
      "Senior Data Engineer",
      "ML Engineer",
    ]);
    expect(within(items[0]!).getByRole("link").getAttribute("href")).toBe(
      "/jobs/0193b0a0-0000-7000-8000-00000000a001",
    );
    expect(
      within(items[1]!).getByText("Apply to Example Bank, or remove it if it no longer fits."),
    ).toBeTruthy();
    expect(screen.queryByText("You're done for today.")).toBeNull();
  });

  it("says the real totals when a list shows only its first items", async () => {
    const today = makeToday({ follow_ups_due: [makeTodayApplication()] });
    api({
      today: { ...today, counts: { ...today.counts, follow_ups_due: 9, saved_not_applied: 4 } },
    });
    open();

    const block = await screen.findByRole("region", { name: "Waiting on you" });
    expect(
      await within(block).findByText("9 follow-ups due · 4 saved jobs not applied to"),
    ).toBeTruthy();
    expect(
      within(block).getByText("Showing 1 of 13. All of them are in Applications."),
    ).toBeTruthy();
  });

  it("leaves a zero count out of the Waiting on you line", async () => {
    const today = makeToday({ follow_ups_due: [makeTodayApplication()] });
    api({
      today: { ...today, counts: { ...today.counts, follow_ups_due: 1, saved_not_applied: 0 } },
    });
    open();

    const block = await screen.findByRole("region", { name: "Waiting on you" });
    expect(await within(block).findByText("1 follow-up due")).toBeTruthy();
    expect(block.textContent).not.toContain("0 saved");
  });

  it("shows interviews coming up with the job, the round, the time, the link and a calendar file", async () => {
    api({ today: makeToday({ interviews_soon: [makeInterview()] }) });
    open();

    const block = await screen.findByRole("region", { name: "Coming up" });
    const item = await within(block).findByRole("listitem");
    expect(within(item).getByRole("link", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(within(item).getByText("Acme Analytics")).toBeTruthy();
    expect(within(item).getByText("Client technical · Video · Pending")).toBeTruthy();
    expect(item.querySelector("time")?.getAttribute("datetime")).toBe("2027-03-16T15:00:00Z");
    expect(within(item).getByRole("link", { name: "Join the meeting" }).getAttribute("href")).toBe(
      "https://meet.example.com/abc",
    );
    expect(within(item).getByRole("link", { name: "Download .ics" })).toBeTruthy();
    expect(within(block).getByRole("link", { name: "All interviews" }).getAttribute("href")).toBe(
      "/applications?tab=interviews",
    );
  });

  it("asks for the questions after a round and brings back weak questions to go over", async () => {
    const ended = makeInterview({ starts_at: "2026-01-05T15:00:00Z", ends_at: null });
    const review = {
      round_id: ended.id,
      question: "How do you size Kafka partitions?",
      skill: "Kafka",
      step: 1,
      due_on: "2026-01-08",
      job: ended.job,
    };
    api({ today: makeToday({ debriefs_due: [ended], reviews_due: [review] }) });
    const sent: unknown[] = [];
    server.use(
      http.post(`/api/v1/rounds/${ended.id}/question-reviews`, async ({ request }) => {
        sent.push(await request.json());
        return HttpResponse.json(ended);
      }),
    );
    open();

    const block = await screen.findByRole("region", { name: "Coming up" });
    const ask = await within(block).findByRole("list", { name: "Questions to write down" });
    expect(within(ask).getByText("1 minute: which questions did they ask?")).toBeTruthy();
    expect(within(ask).getByText("Debrief and thank-you note")).toBeTruthy();
    const again = within(block).getByRole("list", { name: "Questions to go over again" });
    expect(again.textContent).toContain("Felt weak · Kafka · Senior Data Engineer");
    expect(again.textContent).toContain("review 2 of 4");
    fireEvent.click(
      within(again).getByRole("button", {
        name: "I went over it: How do you size Kafka partitions?",
      }),
    );
    await waitFor(() =>
      expect(sent).toEqual([{ question: "How do you size Kafka partitions?", step: 1 }]),
    );
    expect(screen.queryByText("You're done for today.")).toBeNull();
  });

  it("says each block is empty in plain words, and Done for today when nothing is left", async () => {
    api();
    open();

    expect(await screen.findByText("You're done for today.")).toBeTruthy();
    expect(screen.getByText("Nothing is waiting on you.")).toBeTruthy();
    expect(screen.getByText("No new jobs that fit you well since yesterday.")).toBeTruthy();
    expect(screen.getByText("No interviews in the next 7 days.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /look(s)? ghosted/ })).toBeNull();
  });

  it("points to Applications when some applications look ghosted", async () => {
    const today = makeToday();
    api({ today: { ...today, counts: { ...today.counts, maybe_ghosted: 3 } } });
    open();

    const block = await screen.findByRole("region", { name: "Waiting on you" });
    const link = await within(block).findByRole("link", {
      name: "3 applications look ghosted — review",
    });
    expect(link.getAttribute("href")).toBe("/applications#follow-ups-heading");
    expect(screen.queryByText("You're done for today.")).toBeNull();
  });

  it("does not say done when there is no data yet: it says what is missing and the next step", async () => {
    api({ kept: [] });
    open();

    expect(await screen.findByText(/Nothing to show yet/)).toBeTruthy();
    expect(screen.queryByText("You're done for today.")).toBeNull();
    expect(screen.getByRole("link", { name: "Connect Gmail" }).getAttribute("href")).toBe(
      "/settings",
    );
  });

  it("does not ask a person with Gmail already connected to connect it again", async () => {
    api({ kept: [] });
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json({ ...NO_MAILBOX, connected: true })),
    );
    open();

    expect(
      await screen.findByText(/Gmail is connected; no job mail has been kept yet/),
    ).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Connect Gmail" })).toBeNull();
    expect(screen.getByRole("link", { name: "Import your applications" })).toBeTruthy();
  });

  it("says nothing about mail while the mail status fails, and starts each sentence with a capital", async () => {
    api({ kept: [] });
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ error: { code: "x", message: "" } }, { status: 500 }),
      ),
    );
    open();

    expect(await screen.findByText(/Nothing to show yet/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Connect Gmail" })).toBeNull();
    expect(screen.getByRole("link", { name: "Import your applications" })).toBeTruthy();
  });

  it("keeps the page when Today fails: each block says so and can try again", async () => {
    const asked = api({ todayStatus: 500 });
    open();

    expect(await screen.findByRole("heading", { level: 1, name: "Today" })).toBeTruthy();
    for (const name of BLOCKS) {
      const block = await screen.findByRole("region", { name });
      expect(await within(block).findByRole("alert")).toBeTruthy();
    }
    expect(screen.queryByText("You're done for today.")).toBeNull();
    // The three blocks share one request.
    expect(asked.today).toBe(1);

    api({ today: makeToday({ interviews_soon: [makeInterview()] }) });
    fireEvent.click(screen.getAllByRole("button", { name: "Try again" })[0]!);
    expect(await screen.findByRole("link", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says plainly when the account has no access, in each block", async () => {
    api({ todayStatus: 403 });
    open();

    for (const name of BLOCKS) {
      const block = await screen.findByRole("region", { name });
      expect(await within(block).findByText("You don't have access to this.")).toBeTruthy();
    }
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("hides the new jobs when Jobs is not turned on for the account", async () => {
    api({ today: makeToday({ new_matches: [job(1)] }) });
    withFlags({ jobs: false, tracker: true, profile: true });
    open();

    expect(await screen.findByText("You're done for today.")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Best new jobs for you" })).toBeNull();
  });

  it("hides applications and interviews when Applications is not turned on", async () => {
    api({
      today: makeToday({
        follow_ups_due: [makeTodayApplication()],
        interviews_soon: [makeInterview()],
      }),
    });
    withFlags({ jobs: true, tracker: false, profile: true });
    open();

    expect(await screen.findByText("You're done for today.")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Waiting on you" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Coming up" })).toBeNull();
  });
});
