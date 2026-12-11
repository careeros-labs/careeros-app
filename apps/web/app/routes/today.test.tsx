import type { MeOut, TodayOut } from "@careeros/api-client";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeApplication } from "../mocks/applications";
import { makeJob } from "../mocks/jobs";
import { CONNECTED, makeMail } from "../mocks/mail";
import { PREFERENCES, PROFILE } from "../mocks/profile";
import { NO_MAILBOX, renderScreens, server } from "../mocks/test-server";
import { makeInterview, makeToday, makeTodayApplication } from "../mocks/today";
import { NO_RHYTHM } from "../mocks/weeks";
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
        timezone: null,
        needs_acceptance: false,
        locale: "en-US",
        currency: "USD",
      }),
    ),
  );
}

function open() {
  return renderScreens({ "/": Today }, "/");
}

const BLOCKS = ["Your applications", "Best new jobs for you", "Coming up"];

describe("Today", () => {
  it("with no applications and recruiter mail: one Needs you row with the newest mail, and one slim pipeline line", async () => {
    api({ kept: [{ key: "mail_messages", label: "mail", count: 2 }] });
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
      http.get("/api/v1/mail/messages", () =>
        HttpResponse.json({
          items: [
            ...[1, 2].map((n) =>
              makeMail({
                id: `0193b0a0-0000-7000-8000-00000000e00${n}`,
                category: "recruiter_outreach",
                application: null,
              }),
            ),
            // A scam-risk mail is not a card and not counted until the person reports it fine.
            makeMail({
              id: "0193b0a0-0000-7000-8000-00000000e003",
              category: "recruiter_outreach",
              application: null,
              triage: { verdict: "scam risk", overridden: false, reasons: [] },
            }),
          ],
          next_cursor: null,
        }),
      ),
    );
    open();

    const card = await screen.findByRole("region", {
      name: "Recruiter messages without an application",
    });
    // One row says it, once: the old separate card and list are gone.
    expect(screen.getAllByText(/2 recruiter messages/)).toHaveLength(1);
    expect(screen.getByText("2 recruiter messages").parentElement?.textContent).toContain(
      "2 need you",
    );
    expect(card.querySelectorAll("time")).toHaveLength(2);
    expect(screen.queryByRole("region", { name: "Recruiter messages to check" })).toBeNull();
    const row = card.closest("li") as HTMLElement;
    expect(within(row).getByRole("link", { name: "Open Inbox" }).getAttribute("href")).toBe(
      "/inbox",
    );
    // No applications: one slim line, not five empty columns.
    for (const column of ["Saved", "Applied", "Screening", "Interview", "Offer"]) {
      expect(screen.queryByRole("region", { name: column })).toBeNull();
    }
    expect(
      screen.getByText("No applications yet. Save a job or track one from a recruiter mail."),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Find jobs" }).getAttribute("href")).toBe("/jobs");
  });

  it("shows each follow-up once: the plan does not offer it again, and the plan is folded", async () => {
    api({ today: makeToday({ follow_ups_due: [makeTodayApplication({ company_name: "Apex" })] }) });
    open();

    await screen.findByRole("region", { name: "One thing needs you" });
    expect(screen.queryByRole("list", { name: "Ideas from Today" })).toBeNull();
    const fold = screen.getByText("Plan your week").closest("details");
    expect(fold?.open).toBe(false);
    expect(fold?.textContent).toContain("Your plan");
  });

  it("opens with the brief: ranked actions from real lists, and says nothing is sent", async () => {
    api({ today: makeToday({ follow_ups_due: [makeTodayApplication({ company_name: "Apex" })] }) });
    open();

    const brief = await screen.findByRole("region", { name: "One thing needs you" });
    expect(brief.textContent).toContain("Follow up with Apex");
    expect(brief.textContent).toContain("Nothing is sent without your click.");
    expect(within(brief).getByRole("link", { name: "Follow up" }).getAttribute("href")).toBe(
      "/jobs/0193b0a0-0000-7000-8000-00000000a001",
    );
  });

  it("tags the numbers: this week's applications Sure, the answered share Fairly sure", async () => {
    api();
    server.use(
      http.get("/api/v1/applications", () =>
        HttpResponse.json({
          items: [
            makeApplication({ stage: "interview", applied_at: new Date().toISOString() }),
            makeApplication({ id: "x", stage: "applied", applied_at: new Date().toISOString() }),
          ],
          next_cursor: null,
        }),
      ),
    );
    open();

    const tiles = await screen.findByRole("list", { name: "Numbers" });
    expect(within(tiles).getByText("Applications this week").closest("li")?.textContent).toContain(
      "Sure · your applications",
    );
    const answered = within(tiles).getByText("Answered").closest("li");
    expect(answered?.textContent).toContain("1 of 2");
    expect(answered?.textContent).toContain("Fairly sure");
    // No interviews are coming, so that tile is left out.
    expect(within(tiles).queryByText(/Interviews/)).toBeNull();
  });

  it("shows one small line with the weekly rhythm, and nothing before the first review", async () => {
    api();
    open();
    await screen.findByRole("heading", { level: 1 });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByText(/weeks reviewed/)).toBeNull();

    server.use(
      http.get("/api/v1/weeks/rhythm", () =>
        HttpResponse.json({ ...NO_RHYTHM, reviewed: 3, counted: 4, text: "3 of 4 weeks reviewed" }),
      ),
    );
    cleanup();
    open();
    expect(await screen.findByText(/3 of 4 weeks reviewed/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Weekly review" }).getAttribute("href")).toBe(
      "/autopilot",
    );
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

  it("co_eval_04_puts one marked something-different job in its place, and the switch turns it off", async () => {
    api({ today: makeToday({ new_matches: [job(1), job(2)] }) });
    let asked = 0;
    server.use(
      http.get("/api/v1/today/something-different", () => {
        asked += 1;
        return HttpResponse.json({ job: job(9), position: 2 });
      }),
    );
    open();

    const list = await screen.findByRole("list", { name: "New jobs" });
    await waitFor(() => expect(list.children).toHaveLength(3));
    const titles = [...list.children].map((li) => li.querySelector("bdi")?.textContent);
    expect(titles).toEqual(["Job 1", "Job 9", "Job 2"]);
    expect(list.children[1]?.textContent).toContain("Something different");
    expect(list.children[0]?.textContent).not.toContain("Something different");

    fireEvent.click(screen.getByRole("button", { name: "Stop showing a different job" }));
    await waitFor(() => expect(list.children).toHaveLength(2));
    expect(asked).toBe(1);
    expect(localStorage.getItem("careeros.something-different-off")).toBe("1");
    fireEvent.click(screen.getByRole("button", { name: "Show one different job again" }));
    expect(localStorage.getItem("careeros.something-different-off")).toBeNull();
  });

  it("puts applications in stage columns: your move with the API's next step, their move otherwise", async () => {
    api({
      today: makeToday({
        follow_ups_due: [
          makeTodayApplication({ id: "app-1", next_step: "Send Apex a short note." }),
        ],
      }),
    });
    server.use(
      http.get("/api/v1/applications", () =>
        HttpResponse.json({
          items: [
            makeApplication({
              id: "app-1",
              stage: "applied",
              stage_changed_at: "2020-01-01T00:00:00Z",
            }),
            makeApplication({
              id: "app-2",
              stage: "screening",
              job: { ...makeApplication().job, id: "job-2", title: "ML Engineer" },
            }),
          ],
          next_cursor: null,
        }),
      ),
    );
    open();

    const applied = await screen.findByRole("region", { name: "Applied" });
    expect(within(applied).getByText("Your move")).toBeTruthy();
    expect(within(applied).getByText("Send Apex a short note.")).toBeTruthy();
    expect(within(applied).getByText(/^Stale/)).toBeTruthy();
    const screening = screen.getByRole("region", { name: "Screening" });
    expect(within(screening).getByText("Their move")).toBeTruthy();
    // The filter chips narrow the board.
    fireEvent.click(screen.getByRole("button", { name: /^Waiting on them/ }));
    expect(
      within(screen.getByRole("region", { name: "Applied" })).queryByText("Your move"),
    ).toBeNull();
    expect(screen.getByText("ML Engineer")).toBeTruthy();
  });

  it("counts what needs you once: the brief, the chip and the empty text agree", async () => {
    api({
      today: makeToday({
        follow_ups_due: [makeTodayApplication({ id: "app-1" })],
      }),
    });
    server.use(
      http.get("/api/v1/applications", () =>
        HttpResponse.json({
          items: ["app-1", "app-2", "app-3"].map((id) =>
            makeApplication({ id, stage: id === "app-1" ? "applied" : "saved" }),
          ),
          next_cursor: null,
        }),
      ),
    );
    open();

    expect(
      await screen.findByText("Start with this one. 3 applications wait on you below."),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Waiting on you/ }).textContent).toContain("3");
  });

  it("never says nothing needs you while Your move cards wait (saved jobs only)", async () => {
    api();
    server.use(
      http.get("/api/v1/applications", () =>
        HttpResponse.json({ items: [makeApplication({ stage: "saved" })], next_cursor: null }),
      ),
    );
    open();

    expect(await screen.findByText("1 waiting on you")).toBeTruthy();
    expect(screen.queryByText(/Nothing needs you/)).toBeNull();
  });

  it("says when the board shows only the latest applications", async () => {
    api();
    server.use(
      http.get("/api/v1/applications", () =>
        HttpResponse.json({ items: [makeApplication()], next_cursor: "more" }),
      ),
    );
    open();

    expect(
      await screen.findByText(
        "Showing your latest 1 applications. All of them are in Applications.",
      ),
    ).toBeTruthy();
  });

  it("shows interviews coming up with the job, the round, the time, the link and a calendar file", async () => {
    const next = makeInterview({ id: "0193b0a0-0000-7000-8000-0000000000aa" });
    api({ today: makeToday({ interviews_soon: [next, makeInterview()] }) });
    open();

    // The soonest round is the Next interview card, said once; Coming up lists the rest.
    const card = await screen.findByRole("region", { name: "Next interview" });
    expect(within(card).getByRole("link", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(within(card).getByRole("link", { name: "Join the meeting" })).toBeTruthy();
    expect(within(card).getByRole("link", { name: "Add to calendar (.ics)" })).toBeTruthy();
    const block = await screen.findByRole("region", { name: "Coming up" });
    expect(within(block).getAllByRole("listitem")).toHaveLength(1);
    const item = await within(block).findByRole("listitem");
    expect(within(item).getByRole("link", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(within(item).getByText("Acme Analytics")).toBeTruthy();
    expect(within(item).getByText("Client technical · Video · Pending")).toBeTruthy();
    expect(item.querySelector("time")?.getAttribute("datetime")).toBe("2027-03-16T15:00:00Z");
    expect(within(item).getByRole("link", { name: "Join the meeting" }).getAttribute("href")).toBe(
      "https://meet.example.com/abc",
    );
    expect(within(item).getByRole("link", { name: "Add to calendar (.ics)" })).toBeTruthy();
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
    expect(within(ask).getByText("Debrief after the round")).toBeTruthy();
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

  it("lists the notes to send after an interview, with a link to the interviews", async () => {
    const ended = makeInterview();
    api({
      today: makeToday({
        round_nudges: [
          { round_id: ended.id, kind: "thank_you", due_on: "2026-01-05", job: ended.job },
        ],
      }),
    });
    open();
    const block = await screen.findByRole("region", { name: "Coming up" });
    const list = await within(block).findByRole("list", { name: "Notes to send after interviews" });
    expect(list.textContent).toContain("Thank-you note to");
    expect(list.textContent).toContain("is ready to send");
    expect(within(list).getByRole("link", { name: /Open the interview/ })).toBeTruthy();
    expect(screen.queryByText("You're done for today.")).toBeNull();
  });

  it("says each block is empty in plain words, and Done for today when nothing is left", async () => {
    api();
    open();

    expect(await screen.findByText("You're done for today.")).toBeTruthy();
    expect(screen.getByText("Nothing to do yet")).toBeTruthy();
    expect(screen.getByText("No new jobs that fit you well since yesterday.")).toBeTruthy();
    expect(screen.getByText("No interviews in the next 7 days.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /look(s)? ghosted/ })).toBeNull();
  });

  it("points to Applications when some applications look ghosted", async () => {
    const today = makeToday();
    api({ today: { ...today, counts: { ...today.counts, maybe_ghosted: 3 } } });
    open();

    const link = await screen.findByRole("link", {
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
    expect(screen.queryByRole("region", { name: "Your applications" })).toBeNull();
    expect(screen.queryByRole("region", { name: /needs? you/ })).toBeNull();
    expect(screen.queryByRole("region", { name: "Coming up" })).toBeNull();
  });
});
