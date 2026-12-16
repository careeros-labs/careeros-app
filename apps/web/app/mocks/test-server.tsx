import type { MailStatusOut, MeOut, UsageOut } from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import type { ComponentType } from "react";
import { createRoutesStub, useLocation } from "react-router";
import { afterAll, afterEach, beforeAll } from "vitest";

import { moneyClockApi } from "./money-clock";
import { makePlan } from "./plan";
import { NO_RHYTHM } from "./weeks";

// Fake API for screen tests: Ravi is signed in; each test adds the handlers it needs. Fictional data only.
const ravi: MeOut = {
  id: "0193b0a0-0000-7000-8000-000000000001",
  email: "ravi@example.com",
  name: "Ravi",
  role: "member",
  workspace_id: "0193b0a0-0000-7000-8000-000000000002",
  flags: { jobs: true, tracker: true, profile: true },
  needs_acceptance: false,
  timezone: "America/New_York",
  locale: "en-US",
  currency: "USD",
};
// No mailbox connected, and this person may not connect one, unless a test says otherwise.
export const NO_MAILBOX: MailStatusOut = {
  connected: false,
  can_connect: false,
  provider: null,
  address: null,
  scopes: [],
  connected_at: null,
  last_sync_at: null,
  needs_reconnect: false,
  paused: false,
  keep_mail: "until_deleted",
  window_months: 24,
  check_every_minutes: 15,
  older_mail: null,
  auto_move: false,
  rejections_to_confirm: 10,
  rejections_warmup_total: 10,
  last_run: null,
  skip_streak: 0,
  reading_broken: false,
  counts: { messages: 0, jobs: 0, by_category: [] },
  unknown_share: null,
  accuracy: { mails: 0, categories: [] },
};
// No AI used yet, and AI is on.
export const NO_AI_USE: UsageOut = {
  ai_paused: false,
  ai_provider: "anthropic",
  ai_label: "Claude",
  ai_reachable: null,
  items: [
    { feature: "tailor", period: "day", used: 0, limit: 5, resets_at: "2026-12-10T00:00:00Z" },
    { feature: "tailor", period: "month", used: 0, limit: 100, resets_at: "2027-01-01T00:00:00Z" },
  ],
};
export const server = setupServer(
  ...moneyClockApi().handlers,
  http.get("/api/v1/me", () => HttpResponse.json(ravi)),
  // No time counted yet, unless a test says otherwise (NFR-12).
  http.get("/api/v1/autopilot/effort", () =>
    HttpResponse.json({
      today_minutes: 0,
      week_minutes: 0,
      long_days: 0,
      suggest_fewer: false,
      goal_minutes: 10,
    }),
  ),
  http.post("/api/v1/autopilot/effort/minute", () => new HttpResponse(null, { status: 204 })),
  // No "something different" job, unless a test says otherwise.
  // No weekly review yet, unless a test says otherwise.
  http.get("/api/v1/weeks/rhythm", () => HttpResponse.json(NO_RHYTHM)),
  http.get("/api/v1/today/something-different", () => HttpResponse.json(null)),
  http.get("/api/v1/notifications", () =>
    HttpResponse.json({ unread: 0, quiet: false, items: [] }),
  ),
  http.post("/api/v1/notifications/read", () => new HttpResponse(null, { status: 204 })),
  http.get("/api/v1/onboarding", () => HttpResponse.json({ steps_done: [] })),
  http.patch("/api/v1/onboarding", async ({ request }) =>
    HttpResponse.json({ steps_done: ((await request.json()) as { done: string[] }).done }),
  ),
  // No profile yet, unless a test says otherwise.
  http.get("/api/v1/profiles", () => HttpResponse.json([])),
  http.get("/api/v1/profiles/:id/answers", () => HttpResponse.json({ items: [] })),
  // No interviews, follow-ups or job boards, unless a test says otherwise.
  http.get("/api/v1/interviews", () => HttpResponse.json({ items: [] })),
  // A fake full reply to a vendor requirement (fictional).
  http.post("/api/v1/mail/messages/:id/draft", () =>
    HttpResponse.json({
      text: "Hello,\n\nThank you for your email about this role. I am interested.\n\nBest regards,\nRavi",
      used: [],
      hints: [],
      rtr_holders: [],
      full: {
        subject: "Re: Java Developer - Austin, TX",
        text: "Hi {vendor_first},\nThanks for the Java Developer role in Austin, TX. I am interested.\nFit: Java (Wrote Java services); {fit_2}; {fit_3}.\nRate: $65/hr on C2C.\nAvailable: {date}.\nWork status: Green card holder (US permanent resident).\nResume attached.\nCould you share the end client and the contract length?",
        placeholders: ["vendor_first", "fit_2", "fit_3", "date"],
        sources: [
          {
            line: "Rate: $65/hr on C2C.",
            source: "Your rate floor for this tax term (Profile)",
            quote: "Tax term: C2C",
          },
        ],
        gaps: ["Kafka"],
      },
    }),
  ),
  http.get("/api/v1/follow-ups", () => HttpResponse.json({ items: [] })),
  http.get("/api/v1/rounds/:id/drafts", () => HttpResponse.json({})),
  // A clean take-home task, unless a test says otherwise.
  http.post("/api/v1/rounds/:id/task-check", () =>
    HttpResponse.json({
      verdict: "fine",
      line: "No warning signs found in this task. Still read it with care.",
      signals: [],
    }),
  ),
  http.get("/api/v1/follow-ups/settings", () =>
    HttpResponse.json({ follow_up_days: 7, ghost_days: 21 }),
  ),
  // The daily digest is off and none was made, unless a test says otherwise.
  http.get("/api/v1/today/digest/settings", () =>
    HttpResponse.json({ on: false, time: "08:30", time_zone: null }),
  ),
  http.get("/api/v1/today/digest", () => HttpResponse.json(null)),
  http.get("/api/v1/sources/health", () => HttpResponse.json([])),
  http.get("/api/v1/availability", () =>
    HttpResponse.json({ time_zone: "UTC", weekly: [], dates: [] }),
  ),
  http.get("/api/v1/plan", () => HttpResponse.json(makePlan())),
  http.get("/api/v1/admin/sources/suggestions", () => HttpResponse.json([])),
  // No saved Applications views, unless a test says otherwise.
  http.get("/api/v1/applications/views", () => HttpResponse.json([])),
  // Nothing watched, unless a test says otherwise.
  http.get("/api/v1/watches", () => HttpResponse.json({ items: [] })),
  // No referral asks, unless a test says otherwise.
  http.get("/api/v1/referrals", () => HttpResponse.json({ items: [] })),
  // No applications, unless a test says otherwise.
  http.get("/api/v1/applications", () => HttpResponse.json({ items: [], next_cursor: null })),
  // No case studies, unless a test says otherwise.
  http.get("/api/v1/case-studies", () => HttpResponse.json({ items: [] })),
  // No saved searches, unless a test says otherwise.
  http.get("/api/v1/saved-searches", () => HttpResponse.json([])),
  // No warnings about the resumes, unless a test says otherwise.
  http.get("/api/v1/resumes/warnings", () => HttpResponse.json([])),
  http.get("/api/v1/resumes/date-checks", () => HttpResponse.json({ items: [], more: 0 })),
  http.get("/api/v1/resumes/background-check-sheet", () =>
    HttpResponse.json({ resume_id: null, periods: [], warnings: [], more_lines: false }),
  ),
  // No contract details read from a resume, unless a test says otherwise.
  http.get("/api/v1/resumes/:id/engagements", () => HttpResponse.json({ items: [] })),
  // No proof kept, unless a test says otherwise.
  http.get("/api/v1/applications/:id/receipts", () => HttpResponse.json({ items: [] })),
  // No apply runs, unless a test says otherwise.
  http.get("/api/v1/applications/:id/runs", () => HttpResponse.json({ items: [] })),
  // No posting copy from applying, unless a test says otherwise.
  http.get("/api/v1/applications/:id/posting-changes", () =>
    HttpResponse.json({
      has_copy: false,
      applied_at: null,
      checked_at: null,
      board_unchecked_since: null,
      changes: [],
    }),
  ),
  // No RTR or offer to compare, unless a test says otherwise.
  http.get("/api/v1/applications/:id/story-check", ({ params }) =>
    HttpResponse.json({
      application_id: params.id,
      all_consistent: true,
      differences: [],
      sources_read: [],
      fields_compared: [],
      not_checked: ["availability"],
    }),
  ),
  // No applications sent, unless a test says otherwise.
  http.get("/api/v1/insights/signals", ({ request }) =>
    HttpResponse.json({
      days: Number(new URL(request.url).searchParams.get("days") ?? 90),
      applications: 0,
      signals: [
        { signal: "fit", title: "Fit", groups: [] },
        { signal: "sponsorship", title: "Sponsorship in the posting", groups: [] },
        { signal: "poster", title: "Who posted it", groups: [] },
      ],
      note: "Fit is scored with your profile as it is now, not as it was when you applied.",
    }),
  ),
  // Nothing shared yet and no check-in due, unless a test says otherwise.
  http.get("/api/v1/me/bench-card/shares", () =>
    HttpResponse.json({ items: [], still_looking_needed: false }),
  ),
  // An empty submit card, unless a test says otherwise.
  http.get("/api/v1/me/bench-card", () =>
    HttpResponse.json({
      name: null,
      title: null,
      years_experience: null,
      work_status: null,
      available_from: null,
      notice: null,
      location: null,
      workplace: null,
      relocate: null,
      skills: [],
      highlights: [],
      links: [],
      missing: [],
    }),
  ),
  // No records to count before a delete, unless a test says otherwise.
  http.get("/api/v1/me/data-counts", () => HttpResponse.json({ items: [] })),
  // Nothing hidden from search yet, unless a test says otherwise.
  http.get("/api/v1/search-excludes", () => HttpResponse.json({ items: [] })),
  // No events yet, unless a test says otherwise.
  http.get("/api/v1/events", () => HttpResponse.json({ items: [] })),
  // A posting that names nothing we know, unless a test says otherwise.
  http.get("/api/v1/jobs/:jobId/rubric", () =>
    HttpResponse.json({ role: null, priorities: [], note: "Rules only." }),
  ),
  // Fewer than two vendor copies to compare, unless a test says otherwise.
  http.get("/api/v1/jobs/:jobId/likely-first-copy", () =>
    HttpResponse.json({ copies: 0, likely_first: null, reasons: [], highest_rates: [], note: "" }),
  ),
  // Nothing known about the job's trust, unless a test says otherwise.
  http.get("/api/v1/jobs/:jobId/trust", () =>
    HttpResponse.json({ rough_estimate: null, weights_set: false, note: "", inputs: [] }),
  ),
  // No project briefs yet, unless a test says otherwise.
  http.get("/api/v1/projects/briefs", () => HttpResponse.json({ items: [] })),
  // No stories and no tracked jobs yet, unless a test says otherwise.
  http.get("/api/v1/career-paths", () =>
    HttpResponse.json({
      paths: [{ path: "Backend", stories: 0, jobs: 0 }],
      best: null,
      sources: [],
    }),
  ),
  // No work status yet, unless a test says otherwise.
  http.get("/api/v1/bridge-work", () =>
    HttpResponse.json({ items: [], work_status_set: false, note: "Not legal advice." }),
  ),
  // The default split and no answers yet, unless a test says otherwise.
  http.get("/api/v1/insights/channels", () =>
    HttpResponse.json({
      window_days: 56,
      rows: ["direct_employer", "staffing_vendor", "vendor_mail", "referral", "other"].map(
        (channel) => ({
          channel,
          label:
            channel === "direct_employer"
              ? "Direct employer"
              : channel === "staffing_vendor"
                ? "Staffing vendor"
                : channel === "vendor_mail"
                  ? "Vendor email"
                  : channel === "referral"
                    ? "Referral"
                    : "Other",
          applications: 0,
          answers: 0,
          rate: {
            numerator: 0,
            denominator: 0,
            rate: null,
            wilson_low: null,
            wilson_high: null,
            enough_data: false,
            maturity: "still_open",
            text: "0 of 0",
          },
        }),
      ),
      plan: {
        shares: {
          direct_employer: 40,
          staffing_vendor: 25,
          vendor_mail: 15,
          referral: 15,
          other: 5,
        },
        approved_at: null,
      },
      suggestion: null,
      why: ["Too few applications to compare channels (each needs 5 in the last 56 days)."],
      history: [],
    }),
  ),
  // Nothing to widen, unless a test says otherwise.
  http.get("/api/v1/insights/what-if", () =>
    HttpResponse.json({ days: 7, matches: 0, changes: [] }),
  ),
  // No dates saved (no clocks), unless a test says otherwise.
  http.get("/api/v1/me/status", () =>
    HttpResponse.json({
      checked: "2026-12-01",
      clocks: [],
      note: "",
      rules_may_have_changed: false,
      cpt: null,
      visa_grace: null,
    }),
  ),
  // No contracts, so Today shows no runway line, unless a test says otherwise.
  http.get("/api/v1/contracts", () => HttpResponse.json({ items: [], next_cursor: null })),
  // No people yet, unless a test says otherwise.
  http.get("/api/v1/contacts", () => HttpResponse.json({ items: [], next_cursor: null })),
  // No account deletion waiting.
  http.get("/api/v1/me/deletion", () => HttpResponse.json(null)),
  http.get("/api/v1/mail/status", () => HttpResponse.json(NO_MAILBOX)),
  // No mail has a verdict to change, unless a test says otherwise.
  http.put("/api/v1/mail/messages/:id/triage-override", () =>
    HttpResponse.json({ error: { code: "not_found", message: "No such mail." } }, { status: 404 }),
  ),
  // No pinned resume versions, unless a test says otherwise.
  http.get("/api/v1/jobs/:jobId/resume-pins", () => HttpResponse.json([])),
  // EEO questions: "always decline" unless a test says otherwise (CO-ANS-05).
  http.get("/api/v1/profiles/:profileId/eeo-policy", () =>
    HttpResponse.json({ share_policy: "always_decline" }),
  ),
  http.get("/api/v1/fill/question-map/sharing", () =>
    HttpResponse.json({
      share: true,
      disclosure:
        "Help others fill forms: share which saved-answer KEY fits a form question (never your answers; counted only when 10+ people agree)",
    }),
  ),
  http.get("/api/v1/usage", () => HttpResponse.json(NO_AI_USE)),
  http.get("/api/v1/usage/today", () => HttpResponse.json({ items: [] })),
  // No resumes, so a job shows "Add a resume" instead of "Tailor my resume".
  http.get("/api/v1/resumes", () => HttpResponse.json([])),
  // A first visit to the jobs list: nothing new, unless a test says otherwise.
  http.post("/api/v1/jobs/visit", () => HttpResponse.json({ since: null, count: 0 })),
);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
});
afterAll(() => server.close());

function Address() {
  const { pathname, search } = useLocation();
  return <output aria-label="Address">{pathname + search}</output>;
}

/** Renders the screens at `path`, each with an output called "Address" that shows the current URL. */
export function renderScreens(screens: Record<string, ComponentType>, path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const Stub = createRoutesStub(
    Object.entries(screens).map(([route, Screen]) => ({
      path: route,
      Component: () => (
        <>
          <Screen />
          <Address />
        </>
      ),
    })),
  );
  return render(
    <QueryClientProvider client={client}>
      <Stub initialEntries={[path]} />
    </QueryClientProvider>,
  );
}
