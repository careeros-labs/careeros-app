import type {
  AcceptanceIn,
  AnswerIn,
  AnswerOut,
  ApplicationCreateIn,
  ApplicationOut,
  ApplicationUpdateIn,
  ApplicationViewIn,
  ApplicationViewOut,
  ApplyRunOut,
  Availability,
  BulkResult,
  BulkUpdateIn,
  ContactDetails,
  DismissIn,
  DeletionOut,
  ExportOut,
  FollowUpOut,
  DigestSettingsOut,
  FollowUpWaits,
  FindableIn,
  Health,
  HiringSignalIn,
  HiringSignalOut,
  JobCaptureIn,
  JournalEntryIn,
  JournalEntryOut,
  FitOut,
  JobDetail,
  MailMessageOut,
  MeOut,
  MeUpdateIn,
  WeeklyPlanIn,
  PassIn,
  PassedJobsOut,
  PassedOut,
  PreferencesInput,
  PreferencesOutput,
  ProfileOut,
  SavedSearchIn,
  SavedSearchOut,
  SavedSearchPatch,
  SourceHealth,
  SourceIn,
  SourceUpdateIn,
  WatchIn,
  SkillIn,
  StoryCheckOut,
  UsageOut,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";
import { setupWorker } from "msw/browser";

import { ANSWER_KEYS } from "../features/profile/answers";
import { applicationPage, importHandlers, makeApplication } from "./applications";
import { autopilotApi } from "./autopilot";
import { callsApi } from "./calls";
import { peopleApi } from "./contacts";
import { referralsApi } from "./referrals";
import { INSIGHTS } from "./insights";
import { makeContract, moneyApi } from "./money";
import { moneyClockApi } from "./money-clock";
import { networkApi } from "./network";
import { planApi } from "./plan";
import { PROFILE, makeResume } from "./profile";
import { roundsApi } from "./rounds";
import { SOURCES, SUGGESTIONS, SYSTEM_HEALTH } from "./sources";
import { makeDocument, tailorApi } from "./tailor";
import { makeSavedSearch } from "./saved-searches";
import { makeEvent, timelineApi } from "./timeline";
import { PIPELINE_APPS, PIPELINE_MAIL, pipelineToday } from "./pipeline";
import { demoLegal, makeToday, makeTodayApplication } from "./today";
import { watchesApi } from "./watches";
import { NO_RHYTHM } from "./weeks";
import {
  CONTRACT_JOB,
  JOB_RUBRIC,
  JOBS as TEST_JOBS,
  LIKELY_FIRST_COPY,
  makeJob,
  rubricFor,
  searchPage,
  toCard,
} from "./jobs";

const JOBS = [...TEST_JOBS, CONTRACT_JOB];

// Saved jobs live only in this page's memory, so a reload starts empty.
const saved = new Map<string, ApplicationOut>();
// An e2e test or the demo sets this key to start with a fictional job hunt (applications, vendor mail, an interview).
const PIPELINE = localStorage.getItem("careeros.mock.pipeline") === "1";
if (PIPELINE) for (const a of PIPELINE_APPS) saved.set(a.job.id, a);
const views = new Map<string, ApplicationViewOut>();

// shortcut: the mock does not check the stage rules; the real API does.
function bulkChange(body: BulkUpdateIn, item: BulkUpdateIn["items"][number]): BulkResult {
  const current = [...saved.values()].find((a) => a.id === item.id);
  if (!current) return { id: item.id, outcome: "not_found", application: null };
  if (current.version !== item.version)
    return { id: item.id, outcome: "conflict", application: null };
  const tag = (body.tag ?? "").toLowerCase();
  const next: ApplicationOut = {
    ...current,
    stage: body.stage ?? current.stage,
    tags:
      body.action === "add_tag" && !current.tags.includes(tag)
        ? [...current.tags, tag]
        : body.action === "remove_tag"
          ? current.tags.filter((t) => t !== tag)
          : current.tags,
    archived_at:
      body.action === "archive"
        ? (current.archived_at ?? new Date().toISOString())
        : body.action === "unarchive"
          ? null
          : current.archived_at,
  };
  if (JSON.stringify(next) === JSON.stringify(current))
    return { id: item.id, outcome: "unchanged", application: current };
  const changed = { ...next, version: current.version + 1 };
  saved.set(current.job.id, changed);
  return { id: item.id, outcome: "changed", application: changed };
}

// Passes too: only in this page's memory.
const passes = new Map<string, PassedOut>();

// An e2e test sets this key to start as a new person who still has to accept the terms.
const NEW_PERSON = "careeros.mock.new-person";
let accepted = localStorage.getItem(NEW_PERSON) !== "1";
// An e2e test sets this key to be Lina from the team (role admin): board tools and system health.
const ADMIN = localStorage.getItem("careeros.mock.admin") === "1";
// Boards live only in this page's memory; a check reads the board at once.
let boards: SourceHealth[] = [...SOURCES];
// A suggestion leaves the list once its board is added or it is dismissed.
let suggestions = [...SUGGESTIONS];
// An e2e test sets this key to see the Google button; the demo has no Google, so it is off.
const GOOGLE_ON = localStorage.getItem("careeros.mock.google") === "1";
// An e2e test sets this key to see Gmail connected with a few fictional job mails.
const MAIL_ON = localStorage.getItem("careeros.mock.mail") === "1";
const demoMail = (
  id: string,
  fields: Pick<MailMessageOut, "from_address" | "subject" | "category" | "kind" | "reason">,
): MailMessageOut => ({
  id: `0193b0a0-0000-7000-8000-00000000d${id}`,
  received_at: "2026-12-10T14:0" + id.slice(-1) + ":00Z",
  direction: "received",
  last_contact_at: "2026-12-10T14:0" + id.slice(-1) + ":00Z",
  sender_warnings: [],
  document_mention: null,
  application: null,
  suggestions: [],
  moved: null,
  screener: { vendor_key: null, ask: false, answer: null, muted_until: null },
  ...fields,
});
const DEMO_MAIL: MailMessageOut[] = [
  {
    ...demoMail("0a1", {
      from_address: "priya@apex-staffing.example",
      subject: "C2C Sr Data Engineer, Charlotte NC",
      category: "recruiter_outreach",
      kind: "vendor_requirement",
      reason: "Lists a requirement with a client and a rate.",
    }),
    understood: {
      tax_terms: { value: ["c2c"], quote: "Rate: $70-75/hr C2C" },
      pay: {
        min: { amount: "70", currency: "USD", period: "hour" },
        max: { amount: "75", currency: "USD", period: "hour" },
        quote: "Rate: $70-75/hr C2C",
      },
      end_client: { value: "Example Bank", quote: "Client: Example Bank" },
    },
  },
  demoMail("0a2", {
    from_address: "lee@example-bank.example",
    subject: "Re: Platform Engineer",
    category: "recruiter_outreach",
    kind: null,
    reason: "A person at the company writes back.",
  }),
  demoMail("0a3", {
    from_address: "no-reply@hire.example",
    subject: "Thanks for applying",
    category: "confirmation",
    kind: null,
    reason: "Says the application was received.",
  }),
  {
    ...demoMail("0a4", {
      from_address: "hr@quick-placements.example",
      subject: "Data Engineer, start this week",
      category: "recruiter_outreach",
      kind: null,
      reason: "A recruiter reaches out about a role.",
    }),
    triage: {
      verdict: "scam risk",
      overridden: false,
      reasons: [
        {
          code: "pay_to_work",
          text: "Asks you to pay a fee to get work.",
          quote: "you must pay a one-time marketing package of $4,500 first",
        },
      ],
    },
  },
];
let fillSharing = true;
let eeoPolicy = "always_decline";
// Signed in until Sign out; a reload signs in again.
let signedIn = true;
const NOTICE = "draft-2026-12";
// Like the API: until accepted, every other /api/v1 route answers 403.
const OPEN_ROUTES = [
  "/api/v1/health",
  "/api/v1/me",
  "/api/v1/me/acceptance",
  "/api/v1/auth/options",
];

// The welcome steps done (CO-UX-02), in the welcome's order, like the API.
const WELCOME_STEPS = [
  "path",
  "work_status",
  "titles",
  "places",
  "jobs_and_pay",
  "skills",
  "matches",
];
let stepsDone: string[] = [];
const statusDates = new Map<string, { kind: string; ends_on: string }>();
let optStart: string | null = null;
let cptDates: { cpt_start: string; cpt_end: string | null } | null = null;
// Like the API: whole months to today (or the end date), the 12-month mark, our own reminder.
function cptClock({ cpt_start, cpt_end }: { cpt_start: string; cpt_end: string | null }) {
  const today = new Date().toISOString().slice(0, 10);
  const counted = cpt_end && cpt_end < today ? cpt_end : today;
  const a = new Date(cpt_start);
  const b = new Date(counted);
  const months = Math.max(
    0,
    (b.getUTCFullYear() - a.getUTCFullYear()) * 12 +
      b.getUTCMonth() -
      a.getUTCMonth() -
      (b.getUTCDate() < a.getUTCDate() ? 1 : 0),
  );
  const mark = new Date(Date.UTC(a.getUTCFullYear() + 1, a.getUTCMonth(), a.getUTCDate()));
  const over = counted >= mark.toISOString().slice(0, 10);
  const running = !cpt_end || cpt_end > today;
  const left = Math.round((mark.getTime() - Date.parse(today)) / 86_400_000);
  return {
    cpt_start,
    cpt_end,
    months_used: over ? Math.max(12, months) : months,
    limit_months: 12,
    reaches_limit_on: mark.toISOString().slice(0, 10),
    over_limit: over,
    days_left: running ? left : null,
    warning:
      running && left >= 0 && left <= 90
        ? "90 days or fewer left (a CareerOS reminder, not a legal deadline)."
        : null,
    eligibility_note: over
      ? "12 months or more of full-time CPT makes you ineligible for OPT. Part-time CPT does not count. Ask your DSO before you start or extend CPT."
      : null,
    source: "ICE Student and Exchange Visitor Program, Practical Training",
    source_url: "https://www.ice.gov/sevis/practical-training",
  };
}
// Like the API without contracts: every day from the start counts, the start day is day 1.
function optCounter(start: string) {
  const today = Date.parse(new Date().toISOString().slice(0, 10));
  const used = Math.max(0, Math.round((today - Date.parse(start)) / 86_400_000) + 1);
  const limit = statusDates.has("stem_opt_end") ? 150 : 90;
  return {
    id: "0193b0a0-0000-7000-8000-0000000000e9",
    opt_start: start,
    days_used: used,
    limit,
    days_left: Math.max(0, limit - used),
    from_sevis: false,
    sevis_days: null,
    sevis_as_of: null,
    warning:
      used >= limit - 30 ? `Day ${used} of ${limit} without a job. Talk to your DSO now.` : null,
    note: "Your estimate, counted from the contracts in Money. Your DSO's SEVIS count is official: type it here and it wins.",
    source: "CareerOS book idea/people.md",
    needs_confirm: false,
    confirmed_at: new Date().toISOString(),
    version: 1,
  };
}
const STATUS_LABELS: Record<string, string> = {
  ead_end: "EAD ends",
  opt_end: "OPT ends",
  stem_opt_end: "STEM OPT ends",
};
function statusClock({ kind, ends_on }: { kind: string; ends_on: string }) {
  const today = Date.parse(new Date().toISOString().slice(0, 10));
  const days = Math.round((Date.parse(ends_on) - today) / 86_400_000);
  const ead = kind === "ead_end";
  return {
    id: `0193b0a0-0000-7000-8000-${kind === "ead_end" ? "0000000000e1" : kind === "opt_end" ? "0000000000e2" : "0000000000e3"}`,
    kind,
    label: STATUS_LABELS[kind] ?? kind,
    ends_on,
    days_left: days,
    act:
      ead && days >= 0 && days <= 180
        ? "You can file to renew now. For most renewals filed on or after 30 Oct 2025 there is no automatic extension (TPS and a STEM OPT extension differ), so file early."
        : null,
    source: ead
      ? "Federal Register 2025-19702 (30 Oct 2025) and 2026-20955 (14 Oct 2026)"
      : "Your school's DSO",
    needs_confirm: false,
    confirmed_at: new Date().toISOString(),
    version: 1,
  };
}
const runs = new Map<string, ApplyRunOut[]>();
const runsOf = (applicationId: string) => runs.get(applicationId) ?? [];
const receipts = new Map<string, { id: string }[]>();
const receiptsOf = (applicationId: string) => receipts.get(applicationId) ?? [];

let channelPlan: Record<string, number> | null = null;
type DemoEvidence = { id: string; verified: boolean; version: number } & Record<string, unknown>;
let evidence: DemoEvidence[] = [];
let caseStudies: { id: string }[] = [];
let cardShares: ({ id: string; withdrawn_at: string | null } & Record<string, unknown>)[] = [];
let searchExcludes: { id: string; kind: string; value: string; created_at: string }[] = [];
let events: ({ id: string; on: unknown } & Record<string, unknown>)[] = [];
type DemoBrief = { id: string; skill: string; status: string; version: number } & Record<
  string,
  unknown
>;
let briefs: DemoBrief[] = [];
function evidenceItem(over: Record<string, unknown>): DemoEvidence {
  const now = new Date().toISOString();
  return {
    id: crypto.randomUUID(),
    origin: "typed",
    from_interview: false,
    verified: true,
    source_line: null,
    version: 1,
    created_at: now,
    updated_at: now,
    situation: null,
    action: null,
    built: null,
    tools: [],
    result: null,
    metrics: [],
    collaboration: null,
    challenge: null,
    resolution: null,
    skills: [],
    where: null,
    ...over,
  };
}
let profiles: ProfileOut[] = [];
// AI use: a little used, AI on; Pause lives only in this page's memory.
const usage: UsageOut = {
  ai_paused: false,
  ai_provider: "anthropic",
  ai_label: "Claude",
  ai_reachable: null,
  items: [
    { feature: "tailor", period: "day", used: 1, limit: 5, resets_at: "2026-12-10T00:00:00Z" },
    { feature: "tailor", period: "month", used: 12, limit: 100, resets_at: "2027-01-01T00:00:00Z" },
  ],
};
const jobOfApplication = (id: string) => [...saved.values()].find((a) => a.id === id)?.job;
const rounds = roundsApi(jobOfApplication);
const people = peopleApi(jobOfApplication);
const referrals = referralsApi(
  (id) => people.people.find((p) => p.id === id)?.name,
  jobOfApplication,
);
const calls = callsApi(
  (id) => [...saved.values()].find((a) => a.id === id),
  (contactId) =>
    people.people.find((p) => p.id === contactId)?.applications.map((a) => a.application_id) ?? [],
);
// Like saved jobs: only in this page's memory.
let searches: SavedSearchOut[] = [];
const watches = watchesApi();
const timeline = timelineApi();
// Each export is "preparing" the first time it is checked and ready after that.
const exportsChecked = new Map<string, number>();
let deletion: DeletionOut | null = null;
let waits: FollowUpWaits = { follow_up_days: 7, ghost_days: 21 };
// The demo's daily digest: off until turned on; once on, one made-up digest for today.
let digestSettings: DigestSettingsOut = { on: false, time: "08:30", time_zone: null };
let timezone: string | null = null;
let callTimes: Availability = {
  time_zone: "America/Chicago",
  weekly: [{ weekday: 1, starts: "09:00:00", ends: "11:00:00" }],
  dates: [],
};
// A made-up award and no noted signals, for the "Before it is posted" page.
const AWARD: HiringSignalOut = {
  id: "0193b0a0-0000-7000-8000-0000000007a1",
  kind: "award",
  company: "Example Systems",
  summary: "Cloud data platform support for the Department of Example",
  source_url: "https://www.usaspending.gov/search",
  happened_on: "2026-12-03",
  amount_usd: "4000000.00",
  created_at: "2026-12-04T06:00:00Z",
};
let noted: HiringSignalOut[] = [];
const QUIET = new Set(["follow_up_sent", "reply_received", "follow_up_snoozed"]);

// shortcut: no clock here. Applied counts as quiet for weeks and Screening as due for a follow-up,
// until the timeline has a follow-up, a reply or a snooze; the real API counts the days.
function followUps(): FollowUpOut[] {
  return [...saved.values()].flatMap((a) => {
    const reason =
      a.stage === "applied" ? "maybe_ghosted" : a.stage === "screening" ? "follow_up" : null;
    const answered = timeline.events.get(a.id)?.some((e) => QUIET.has(e.type));
    if (!reason || answered) return [];
    const at = a.stage_changed_at;
    return [
      {
        application_id: a.id,
        stage: a.stage,
        job: a.job,
        reason,
        due_on: at.slice(0, 10),
        last_activity_at: at,
      },
    ];
  });
}
let preferences: PreferencesOutput | null = null;
let contact: ContactDetails = { phone_consent: false };
// Skills added with "I have this"; only in this page's memory.
let mySkills: string[] = [];
const answers = new Map<string, AnswerOut>();
const plan = planApi();
// Journal entries, newest first; only in this page's memory.
let journal: JournalEntryOut[] = [];

// shortcut: a tiny stand-in for the backend's fit, only the C2C pay floor; enough to show the screens.
function fitFor(job: JobDetail): FitOut | null {
  const floor = preferences?.rate_floors?.find((f) => f.tax_term === "c2c");
  if (!floor) return null;
  const pay = job.pay?.min;
  if (!pay || pay.period !== floor.period) {
    return {
      score: 60,
      label: "fair",
      reasons: [{ fact: "pay", status: "check", text: "The posting didn't say the pay." }],
    };
  }
  const meets = Number(pay.amount) >= Number(floor.amount);
  const words = meets ? "meets" : "is below";
  return {
    score: meets ? 86 : 40,
    label: meets ? "excellent" : "low",
    reasons: [
      {
        fact: "pay",
        status: meets ? "match" : "miss",
        text: `Pay from $${pay.amount}/${pay.period} ${words} your C2C floor of $${floor.amount}/${floor.period}.`,
      },
    ],
  };
}

function withApplication(job: JobDetail): JobDetail {
  const application = saved.get(job.id);
  return {
    ...job,
    fit: fitFor(job),
    my_application: application ? { id: application.id, stage: application.stage } : null,
    watching: watches.watching(job),
    skills: withMySkills(job.skills),
    passed: passes.get(job.id) ?? null,
  };
}

// shortcut: the mock only marks skills added with "I have this"; the API also reads your profile.
function withMySkills(skills: JobDetail["skills"]): JobDetail["skills"] {
  const mine = new Set(mySkills.map((s) => s.toLowerCase()));
  const required = skills.required.map((s) => ({
    ...s,
    have: s.have || mine.has(s.name.toLowerCase()),
  }));
  const have = required.filter((s) => s.have).length;
  return {
    ...skills,
    required,
    summary: `You match ${have} of ${required.length} required skills.`,
  };
}

// Fake API for `VITE_API_MOCKS=1 pnpm dev` and the e2e tests. Fictional data only.
export const worker = setupWorker(
  http.all("/api/v1/*", ({ request }) => {
    if (accepted || OPEN_ROUTES.includes(new URL(request.url).pathname)) return;
    const error = { code: "acceptance_required", message: "Accept the terms first." };
    return HttpResponse.json({ error }, { status: 403 });
  }),
  http.post("/api/v1/me/acceptance", async ({ request }) => {
    const body = (await request.json()) as AcceptanceIn;
    if (body.terms_version !== NOTICE || body.privacy_version !== NOTICE) {
      const details = { terms_version: NOTICE, privacy_version: NOTICE };
      const error = { code: "validation_failed", message: "The terms changed.", details };
      return HttpResponse.json({ error }, { status: 422 });
    }
    accepted = true;
    localStorage.removeItem(NEW_PERSON);
    return new HttpResponse(null, { status: 204 });
  }),
  http.post("/auth/logout", () => {
    signedIn = false;
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/v1/health", () => HttpResponse.json<Health>({ status: "ok", version: "mock" })),
  // shortcut: the bell starts empty here; the real API builds it from your records (CO-NTF-03).
  http.get("/api/v1/notifications", () =>
    HttpResponse.json({ unread: 0, quiet: false, items: [] }),
  ),
  http.post("/api/v1/notifications/read", () => new HttpResponse(null, { status: 204 })),
  http.get("/api/v1/onboarding", () => HttpResponse.json({ steps_done: stepsDone })),
  http.patch("/api/v1/onboarding", async ({ request }) => {
    const { done } = (await request.json()) as { done: string[] };
    stepsDone = WELCOME_STEPS.filter((step) => stepsDone.includes(step) || done.includes(step));
    return HttpResponse.json({ steps_done: stepsDone });
  }),
  http.get("/api/v1/auth/options", () => HttpResponse.json({ google: GOOGLE_ON })),
  http.get("/api/v1/me", () =>
    signedIn
      ? HttpResponse.json<MeOut>(me())
      : HttpResponse.json({ error: { code: "unauthenticated", message: "" } }, { status: 401 }),
  ),
  // shortcut: any name is saved here; the real API accepts only real IANA zones.
  http.patch("/api/v1/me", async ({ request }) => {
    // Each field may be left out: only what is sent changes.
    const changes = (await request.json()) as MeUpdateIn;
    if ("timezone" in changes) timezone = changes.timezone ?? null;
    return HttpResponse.json<MeOut>(me());
  }),
  // No live stream in the mocks (204 closes it): the screens poll for their answers, as they do
  // whenever the real stream is down.
  http.get("/api/v1/live", () => new HttpResponse(null, { status: 204 })),
  // shortcut: only the text and tax-term filters work here; the real API does the rest.
  http.get("/api/v1/jobs/search", ({ request }) => {
    const params = new URL(request.url).searchParams;
    const q = params.get("q")?.toLowerCase() ?? "";
    const terms = params.getAll("tax_terms");
    const onlyWatched = params.get("watched") === "true";
    const withPassed = params.get("include_passed") === "true";
    const found = JOBS.map(withApplication).filter(
      (job) =>
        (withPassed || !passes.has(job.id)) &&
        job.title.toLowerCase().includes(q) &&
        (terms.length === 0 || terms.some((t) => job.tax_terms.value?.some((v) => v === t))) &&
        (!onlyWatched || (job.watching ?? []).length > 0),
    );
    return HttpResponse.json(searchPage(found));
  }),
  // shortcut: a link alone gives a demo job from the link's last part; pasted text makes a private job titled by its first line.
  http.post("/api/v1/jobs/capture", async ({ request }) => {
    const { url, text } = (await request.json()) as JobCaptureIn;
    const title =
      text
        ?.split("\n")
        .find((line) => line.trim())
        ?.trim() ?? new URL(url).pathname.split("/").filter(Boolean).pop();
    // like the server: pasted text is used as it is; only a link alone is read (and may fail)
    if (!title || (!text && url.includes("unreadable"))) {
      const error = { code: "page_not_readable", message: "We could not read that page." };
      return HttpResponse.json({ error }, { status: 422 });
    }
    const unknown = { value: null, quote: null, source: null, confidence: null };
    const job = makeJob({
      id: crypto.randomUUID(),
      title,
      company: null,
      tax_terms: unknown,
      employment_type: unknown,
      pay: null,
      description: text ?? "",
      apply_url: url,
      source: { name: "Added by you", url },
    });
    JOBS.push(job);
    return HttpResponse.json(toCard(withApplication(job)), { status: 201 });
  }),
  http.get("/api/v1/watches", () => HttpResponse.json(watches.list())),
  http.post("/api/v1/watches", async ({ request }) => {
    const [watch, created] = watches.add((await request.json()) as WatchIn);
    return HttpResponse.json(watch, { status: created ? 201 : 200 });
  }),
  http.delete("/api/v1/watches/:watchId", ({ params }) =>
    watches.remove(String(params.watchId))
      ? new HttpResponse(null, { status: 204 })
      : HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 }),
  ),
  // Last looked on 8 Dec: the jobs first seen later count as new.
  http.post("/api/v1/jobs/visit", () =>
    HttpResponse.json({ since: "2026-12-08T09:05:00Z", count: 1 }),
  ),
  http.get("/api/v1/jobs/passed", () => {
    const items = JOBS.filter((job) => passes.has(job.id)).map(withApplication);
    return HttpResponse.json<PassedJobsOut>({ items: items.map(toCard), next_cursor: null });
  }),
  http.post("/api/v1/jobs/:jobId/pass", async ({ request, params }) => {
    const { reason = null, note = null } = (await request.json()) as PassIn;
    passes.set(String(params.jobId), { reason, note, at: new Date().toISOString() });
    return new HttpResponse(null, { status: 204 });
  }),
  http.delete("/api/v1/jobs/:jobId/pass", ({ params }) => {
    passes.delete(String(params.jobId));
    return new HttpResponse(null, { status: 204 });
  }),
  // shortcut: every job shows the same fictional data-job rubric, except its work-authorization line.
  http.get("/api/v1/jobs/:jobId/rubric", ({ params }) => {
    const job = JOBS.find((j) => j.id === params.jobId);
    return HttpResponse.json(job ? rubricFor(job) : JOB_RUBRIC);
  }),
  // Shown only for a job with other copies of its opening.
  http.get("/api/v1/jobs/:jobId/likely-first-copy", () => HttpResponse.json(LIKELY_FIRST_COPY)),
  http.get("/api/v1/jobs/:jobId/trust", () =>
    HttpResponse.json({
      rough_estimate: 50,
      weights_set: false,
      note: "Starts at 50. Each input we know adds or removes points; an input marked not known adds nothing. A hint to check, never a verdict.",
      inputs: [
        {
          code: "posting_signs",
          label: "Warning signs in the posting",
          known: true,
          value: "no warning sign found (this is not proof)",
          source: "Our rules on the words of the posting.",
          points: 0,
        },
        {
          code: "domain_age",
          label: "Age of the sender's domain",
          known: false,
          value: "not known",
          source: "Needs a public RDAP lookup, which this page does not make.",
          points: 0,
        },
      ],
    }),
  ),
  http.get("/api/v1/jobs/:jobId", ({ params }) => {
    const job = JOBS.find((j) => j.id === params.jobId);
    return job
      ? HttpResponse.json(withApplication(job))
      : HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
  }),
  http.post("/api/v1/applications", async ({ request }) => {
    const { job_id } = (await request.json()) as ApplicationCreateIn;
    const job = JOBS.find((j) => j.id === job_id);
    if (!job)
      return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
    const now = new Date().toISOString();
    const application = makeApplication({
      id: crypto.randomUUID(),
      version: 1,
      stage_changed_at: now,
      created_at: now,
      job: {
        id: job.id,
        title: job.title,
        company_name: job.company?.name ?? null,
        workplace: job.workplace,
      },
    });
    saved.set(job.id, saved.get(job.id) ?? application);
    return HttpResponse.json(saved.get(job.id), { status: 201 });
  }),
  // "Did you submit it?" Yes: a saved or new application becomes applied; a later stage stays.
  http.post("/api/v1/applications/submitted", async ({ request }) => {
    const { job_id } = (await request.json()) as { job_id: string };
    const job = JOBS.find((j) => j.id === job_id);
    if (!job)
      return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
    const now = new Date().toISOString();
    const before = saved.get(job.id);
    const application =
      before && before.stage !== "saved"
        ? before
        : makeApplication({
            ...before,
            id: before?.id ?? crypto.randomUUID(),
            stage: "applied",
            version: (before?.version ?? 0) + 1,
            stage_changed_at: now,
            applied_at: now,
            created_at: before?.created_at ?? now,
            job: {
              id: job.id,
              title: job.title,
              company_name: job.company?.name ?? null,
              workplace: job.workplace,
            },
          });
    saved.set(job.id, application);
    return HttpResponse.json({ application, resume_document_id: null });
  }),
  http.get("/api/v1/applications", ({ request }) => {
    const params = new URL(request.url).searchParams;
    const stages = params.getAll("stage");
    const tag = params.get("tag");
    const archived = params.get("archived") === "true";
    const items = [...saved.values()].filter(
      (a) =>
        (stages.length === 0 || stages.includes(a.stage)) &&
        (!tag || a.tags.includes(tag)) &&
        (a.archived_at !== null) === archived,
    );
    if (params.get("sort") === "changed_asc") items.reverse();
    return HttpResponse.json(applicationPage(items));
  }),
  http.post("/api/v1/applications/bulk", async ({ request }) => {
    const body = (await request.json()) as BulkUpdateIn;
    return HttpResponse.json({ results: body.items.map((item) => bulkChange(body, item)) });
  }),
  http.get("/api/v1/applications/views", () =>
    HttpResponse.json([...views.values()].sort((a, b) => a.name.localeCompare(b.name))),
  ),
  http.post("/api/v1/applications/views", async ({ request }) => {
    const body = (await request.json()) as ApplicationViewIn;
    const before = [...views.values()].find((v) => v.name === body.name);
    const view = {
      id: before?.id ?? crypto.randomUUID(),
      name: body.name,
      settings: body.settings,
      updated_at: new Date().toISOString(),
    };
    views.set(view.id, view);
    return HttpResponse.json(view, { status: before ? 200 : 201 });
  }),
  http.delete("/api/v1/applications/views/:id", ({ params }) =>
    views.delete(String(params.id))
      ? new HttpResponse(null, { status: 204 })
      : HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 }),
  ),
  ...importHandlers,
  http.get("/api/v1/applications/:id", ({ params }) => {
    const current = [...saved.values()].find((a) => a.id === params.id);
    return current
      ? HttpResponse.json(current)
      : HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
  }),
  ...timeline.handlers,
  http.get("/api/v1/follow-ups", () => HttpResponse.json({ items: followUps() })),
  http.get("/api/v1/me/deletion", () => HttpResponse.json(deletion)),
  http.delete("/api/v1/me", () => {
    const now = Date.now();
    deletion ??= {
      requested_at: new Date(now).toISOString(),
      due_at: new Date(now + 30 * 86_400_000).toISOString(),
    };
    return HttpResponse.json(deletion, { status: 202 });
  }),
  http.delete("/api/v1/me/deletion", () => {
    if (!deletion)
      return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
    deletion = null;
    return new HttpResponse(null, { status: 204 });
  }),
  http.post("/api/v1/me/export", () => {
    const id = crypto.randomUUID();
    exportsChecked.set(id, 0);
    const requested_at = new Date().toISOString();
    const job: ExportOut = {
      id,
      status: "preparing",
      requested_at,
      ready_at: null,
      expires_at: null,
    };
    return HttpResponse.json(job, { status: 202 });
  }),
  http.get("/api/v1/me/exports/:id", ({ params }) => {
    const id = String(params.id);
    const checks = (exportsChecked.get(id) ?? 0) + 1;
    exportsChecked.set(id, checks);
    const now = new Date();
    const ready = checks > 1;
    return HttpResponse.json<ExportOut>({
      id,
      status: ready ? "ready" : "preparing",
      requested_at: now.toISOString(),
      ready_at: ready ? now.toISOString() : null,
      expires_at: ready ? new Date(now.getTime() + 86_400_000).toISOString() : null,
    });
  }),
  http.get("/api/v1/me/exports/:id/file", () =>
    HttpResponse.json(
      { format: "careeros-export", account: { email: "ravi@example.com", name: "Ravi" } },
      { headers: { "Content-Disposition": 'attachment; filename="careeros-export.json"' } },
    ),
  ),
  http.get("/api/v1/availability", () => HttpResponse.json(callTimes)),
  http.put("/api/v1/availability", async ({ request }) => {
    callTimes = (await request.json()) as Availability;
    return HttpResponse.json(callTimes);
  }),
  http.get("/api/v1/signals", ({ request }) => {
    const kind = new URL(request.url).searchParams.get("kind");
    // Like the API: one kind at a time; without a kind, the ones you noted.
    const items = kind === "award" ? [AWARD] : noted;
    return HttpResponse.json({ items, next_cursor: null });
  }),
  http.post("/api/v1/signals", async ({ request }) => {
    const body = (await request.json()) as HiringSignalIn;
    const made: HiringSignalOut = {
      id: crypto.randomUUID(),
      kind: "mine",
      company: body.company,
      summary: body.summary,
      source_url: body.source_url ?? null,
      happened_on: body.happened_on ?? null,
      amount_usd: null,
      created_at: new Date().toISOString(),
    };
    noted = [made, ...noted];
    return HttpResponse.json(made, { status: 201 });
  }),
  http.delete("/api/v1/signals/:id", ({ params }) => {
    noted = noted.filter((s) => s.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/v1/today/digest/settings", () => HttpResponse.json(digestSettings)),
  http.put("/api/v1/today/digest/settings", async ({ request }) => {
    digestSettings = (await request.json()) as DigestSettingsOut;
    return HttpResponse.json(digestSettings);
  }),
  http.get("/api/v1/today/digest", () =>
    HttpResponse.json(
      digestSettings.on
        ? {
            local_date: new Date().toISOString().slice(0, 10),
            title: "3 decisions · about 3 min",
            decisions: 3,
            counts: {
              follow_ups_due: 1,
              new_matches: 2,
              saved_not_applied: 0,
              interviews_soon: 0,
              maybe_ghosted: 0,
              debriefs_due: 0,
              reviews_due: 0,
            },
            legal_due: false,
            made_at: new Date().toISOString(),
          }
        : null,
    ),
  ),
  http.get("/api/v1/follow-ups/settings", () => HttpResponse.json(waits)),
  http.put("/api/v1/follow-ups/settings", async ({ request }) => {
    waits = (await request.json()) as FollowUpWaits;
    return HttpResponse.json(waits);
  }),
  http.patch("/api/v1/applications/:id", async ({ request, params }) => {
    const current = [...saved.values()].find((a) => a.id === params.id);
    if (!current)
      return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
    if (request.headers.get("If-Match") !== `"${current.version}"`) {
      return HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
    }
    const { stage } = (await request.json()) as ApplicationUpdateIn;
    const next = { ...current, stage, version: current.version + 1 };
    saved.set(current.job.id, next);
    timeline.add(
      current.id,
      makeEvent({
        id: crypto.randomUUID(),
        type: "stage_changed",
        at: new Date().toISOString(),
        from_stage: current.stage,
        to_stage: stage,
      }),
    );
    return HttpResponse.json(next);
  }),
  http.post("/api/v1/assistant/ask", () =>
    HttpResponse.json({
      answer: "One job fits: Spark Engineer at Acme Analytics.",
      certainty: "Fairly sure",
      tools_used: [
        { tool: "search_jobs", args: { q: "spark" }, summary: "Searched your jobs: 1 jobs shown" },
      ],
      drafts: [],
    }),
  ),
  // shortcut: new matches are the jobs the mock fit calls excellent; follow-ups and saved jobs stay empty.
  // No weekly review yet, unless a test says otherwise.
  http.get("/api/v1/weeks/rhythm", () => HttpResponse.json(NO_RHYTHM)),
  http.get("/api/v1/today/something-different", () => HttpResponse.json(null)),
  http.get("/api/v1/today", () => {
    if (PIPELINE) return HttpResponse.json(pipelineToday());
    const now = Date.now();
    const soon = rounds.rounds.filter(
      (r) => Date.parse(r.starts_at) > now && Date.parse(r.starts_at) < now + 7 * 86_400_000,
    );
    return HttpResponse.json(
      makeToday({
        follow_ups_due: [
          makeTodayApplication({ company_name: "Apex Staffing", job_title: "Data Engineer (C2C)" }),
        ],
        new_matches: JOBS.map(withApplication)
          .filter((job) => job.fit?.label === "excellent" && !job.my_application && !job.passed)
          .slice(0, 5),
        interviews_soon: soon.flatMap((r) => {
          const job = [...saved.values()].find((a) => a.id === r.application_id)?.job;
          return job ? [{ ...r, job }] : [];
        }),
        legal_reconfirm: demoLegal.stale ? { items: [demoLegal.question] } : null,
      }),
    );
  }),
  http.post("/api/v1/me/legal/confirm", () => {
    demoLegal.stale = false;
    return HttpResponse.json({ items: [] });
  }),
  http.get("/api/v1/plan", () => HttpResponse.json(plan.get())),
  http.put("/api/v1/plan", async ({ request }) =>
    HttpResponse.json(plan.put((await request.json()) as WeeklyPlanIn)),
  ),
  http.post("/api/v1/plan/findable", async ({ request }) =>
    HttpResponse.json(plan.findable((await request.json()) as FindableIn)),
  ),
  // Work permit dates: kept in this page only; days left counted like the API, in UTC.
  http.get("/api/v1/me/status", () =>
    HttpResponse.json({
      clocks: [...statusDates.values()].map(statusClock),
      unemployment: optStart ? optCounter(optStart) : null,
      cpt: cptDates ? cptClock(cptDates) : null,
      visa_grace: null,
      checked: "2026-12-09",
      rules_may_have_changed: false,
      note: "General information, not legal advice. Your school's DSO or an immigration lawyer decides your case.",
    }),
  ),
  http.put("/api/v1/me/status/unemployment", async ({ request }) => {
    const body = (await request.json()) as { opt_start: string; consent: boolean };
    optStart = body.opt_start;
    return HttpResponse.json(optCounter(body.opt_start));
  }),
  http.put("/api/v1/me/status/cpt", async ({ request }) => {
    const body = (await request.json()) as {
      cpt_start: string;
      cpt_end?: string | null;
      consent: boolean;
    };
    if (!body.consent) {
      return HttpResponse.json(
        { error: { code: "consent_required", message: "", details: { field: "consent" } } },
        { status: 422 },
      );
    }
    cptDates = { cpt_start: body.cpt_start, cpt_end: body.cpt_end ?? null };
    return HttpResponse.json(cptClock(cptDates));
  }),
  http.delete("/api/v1/me/status/cpt", () => {
    cptDates = null;
    return new HttpResponse(null, { status: 204 });
  }),
  http.put("/api/v1/me/status/:kind", async ({ request, params }) => {
    const body = (await request.json()) as { ends_on: string; consent: boolean };
    if (!body.consent) {
      return HttpResponse.json(
        { error: { code: "consent_required", message: "", details: { field: "consent" } } },
        { status: 422 },
      );
    }
    statusDates.set(String(params.kind), { kind: String(params.kind), ends_on: body.ends_on });
    return HttpResponse.json(statusClock({ kind: String(params.kind), ends_on: body.ends_on }));
  }),
  http.delete("/api/v1/me/status/:kind", ({ params }) => {
    statusDates.delete(String(params.kind));
    return new HttpResponse(null, { status: 204 });
  }),
  http.delete("/api/v1/me/status", () => {
    statusDates.clear();
    optStart = null;
    cptDates = null;
    return new HttpResponse(null, { status: 204 });
  }),
  // Fixed demo numbers; the API scores the week's jobs with a looser copy of the preferences.
  http.get("/api/v1/insights/what-if", () =>
    HttpResponse.json({
      days: 7,
      matches: 3,
      changes: [
        {
          key: "any_tax_term",
          text: "If any tax term were fine",
          more: 2,
          examples: ["Data Engineer (W2)", "Analytics Engineer"],
        },
        { key: "lower_pay", text: "If your lowest pay were 10% lower", more: 0, examples: [] },
      ],
    }),
  ),
  // Apply runs: no browser helper in the mock, so a new run waits for the person (this page only).
  http.get("/api/v1/applications/:id/runs", ({ params }) =>
    HttpResponse.json({ items: runsOf(String(params.id)) }),
  ),
  http.post("/api/v1/applications/:id/runs", ({ params }) => {
    const run: ApplyRunOut = {
      id: crypto.randomUUID(),
      application_id: String(params.id),
      job_id: crypto.randomUUID(),
      state: "needs_person",
      reason: "The browser helper fills the form; you press Submit.",
      started_at: new Date().toISOString(),
      finished_at: null,
      proof_text: null,
      proof_url: null,
      failure_reason: null,
    };
    runs.set(run.application_id, [run, ...runsOf(run.application_id)]);
    return HttpResponse.json(run, { status: 202 });
  }),
  http.post("/api/v1/runs/:id/:end", ({ params }) => {
    const state: ApplyRunOut["state"] = params.end === "cancel" ? "cancelled" : "submitted";
    for (const [key, list] of runs) {
      const found = list.find((r) => r.id === params.id);
      if (!found) continue;
      const ended = { ...found, state, reason: null, finished_at: new Date().toISOString() };
      runs.set(
        key,
        list.map((r) => (r === found ? ended : r)),
      );
      return HttpResponse.json(ended);
    }
    return HttpResponse.json(
      { error: { code: "not_found", message: "Not found." } },
      { status: 404 },
    );
  }),
  // Proof per application: kept in this page only.
  http.get("/api/v1/applications/:id/receipts", ({ params }) =>
    HttpResponse.json({ items: receiptsOf(String(params.id)) }),
  ),
  // Same story check: the vendor's mail said $70/hr, the RTR says $65/hr (fictional).
  http.get("/api/v1/applications/:id/story-check", ({ params }) =>
    HttpResponse.json<StoryCheckOut>({
      application_id: String(params.id),
      all_consistent: false,
      differences: [
        {
          field: "rate",
          level: "differs",
          different_tax_terms: false,
          missing_in: [],
          values: [
            {
              source: "vendor_mail",
              vendor: "Meera Shah",
              value: "$70/hr",
              quote: "$70/hr C2C",
              at: "2026-12-03T15:00:00Z",
            },
            {
              source: "rtr",
              vendor: "Apex Staffing",
              value: "$65/hr",
              quote: "Rate per hour: 65.00",
              at: "2026-12-05T15:00:00Z",
            },
          ],
        },
      ],
      sources_read: ["vendor_mail", "rtr"],
      fields_compared: ["rate"],
      not_checked: ["availability"],
    }),
  ),
  http.post("/api/v1/applications/:id/receipts/:what", ({ params }) => {
    const what = String(params.what);
    const kind = what === "posting" ? "posting" : what === "text" ? "confirmation_text" : "file";
    const now = new Date().toISOString();
    const receipt = {
      id: crypto.randomUUID(),
      kind,
      content_type:
        kind === "posting" ? "application/json" : kind === "file" ? "image/png" : "text/plain",
      size_bytes: 1,
      automatic: false,
      happened_at: now,
      created_at: now,
    };
    receipts.set(String(params.id), [receipt, ...receiptsOf(String(params.id))]);
    return HttpResponse.json(receipt, { status: 201 });
  }),
  http.delete("/api/v1/applications/:id/receipts/:receiptId", ({ params }) => {
    receipts.set(
      String(params.id),
      receiptsOf(String(params.id)).filter((r) => r.id !== params.receiptId),
    );
    return new HttpResponse(null, { status: 204 });
  }),
  // Posting changes since applying: one fixed fictional change.
  http.get("/api/v1/applications/:id/posting-changes", () =>
    HttpResponse.json({
      has_copy: true,
      applied_at: "2026-12-03T15:00:00Z",
      checked_at: "2026-12-09T08:00:00Z",
      board_unchecked_since: null,
      changes: [
        {
          field: "pay",
          before: "$75/hr",
          after: "$70/hr",
          before_quote: "Rate: $75/hr C2C.",
          after_quote: "Rate: $70/hr C2C.",
        },
      ],
    }),
  ),
  // LinkedIn check: a fixed demo answer; the real API compares with the newest resume.
  http.post("/api/v1/linkedin-check", () =>
    HttpResponse.json({
      mismatches: ["LinkedIn lists Example Health; your resume does not name it."],
      linkedin_roles: 2,
      resume_roles: 2,
      note: "Rules only, no AI: dated job lines are compared by employer. Nothing you paste is stored. Advice only: change your resume or LinkedIn yourself.",
    }),
  ),
  // Signal outcomes: fixed demo numbers.
  http.get("/api/v1/insights/signals", ({ request }) =>
    HttpResponse.json({
      days: Number(new URL(request.url).searchParams.get("days") ?? 90),
      applications: 9,
      signals: [
        {
          signal: "fit",
          title: "Fit",
          groups: [
            {
              value: "excellent",
              label: "Excellent fit",
              sent: 5,
              reply: {
                numerator: 3,
                denominator: 5,
                rate: null,
                wilson_low: null,
                wilson_high: null,
                enough_data: false,
                maturity: "still_open",
                text: "3 of 5",
              },
              interview: {
                numerator: 2,
                denominator: 5,
                rate: null,
                wilson_low: null,
                wilson_high: null,
                enough_data: false,
                maturity: "still_open",
                text: "2 of 5",
              },
              offer: {
                numerator: 0,
                denominator: 5,
                rate: null,
                wilson_low: null,
                wilson_high: null,
                enough_data: false,
                maturity: "still_open",
                text: "0 of 5",
              },
            },
            {
              value: "fair",
              label: "Fair fit",
              sent: 4,
              reply: {
                numerator: 1,
                denominator: 4,
                rate: null,
                wilson_low: null,
                wilson_high: null,
                enough_data: false,
                maturity: "still_open",
                text: "1 of 4",
              },
              interview: {
                numerator: 0,
                denominator: 4,
                rate: null,
                wilson_low: null,
                wilson_high: null,
                enough_data: false,
                maturity: "still_open",
                text: "0 of 4",
              },
              offer: {
                numerator: 0,
                denominator: 4,
                rate: null,
                wilson_low: null,
                wilson_high: null,
                enough_data: false,
                maturity: "still_open",
                text: "0 of 4",
              },
            },
          ],
        },
        { signal: "sponsorship", title: "Sponsorship in the posting", groups: [] },
        { signal: "poster", title: "Who posted it", groups: [] },
      ],
      note: "Fit is scored with your profile as it is now, not as it was when you applied.",
    }),
  ),
  // Channel shares: fixed demo answers; approving keeps the split in this page only.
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
          applications: channel === "direct_employer" ? 10 : channel === "staffing_vendor" ? 10 : 0,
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
        shares: channelPlan ?? {
          direct_employer: 40,
          staffing_vendor: 25,
          vendor_mail: 15,
          referral: 15,
          other: 5,
        },
        approved_at: channelPlan ? new Date().toISOString() : null,
      },
      suggestion: channelPlan
        ? null
        : {
            ...{
              direct_employer: 40,
              staffing_vendor: 25,
              vendor_mail: 15,
              referral: 15,
              other: 5,
            },
            direct_employer: 14,
            staffing_vendor: 51,
          },
      why: [
        "Direct employer: 1 answer from 10 applications",
        "Staffing vendor: 6 answers from 10 applications",
      ],
      history: channelPlan ? [{ shares: channelPlan, approved_at: new Date().toISOString() }] : [],
    }),
  ),
  // Submit card shares: kept in this page only, newest first; no check-in is due in the demo.
  http.get("/api/v1/me/bench-card/shares", () =>
    HttpResponse.json({ items: cardShares, still_looking_needed: false }),
  ),
  http.post("/api/v1/me/bench-card/shares", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    const made = {
      id: crypto.randomUUID(),
      ...body,
      shared_at: new Date().toISOString(),
      withdrawn_at: null,
    };
    cardShares = [made, ...cardShares];
    return HttpResponse.json(made, { status: 201 });
  }),
  http.post("/api/v1/me/bench-card/shares/:id/withdraw", ({ params }) => {
    cardShares = cardShares.map((s) =>
      s.id === params.id ? { ...s, withdrawn_at: new Date().toISOString() } : s,
    );
    return HttpResponse.json(cardShares.find((s) => s.id === params.id));
  }),
  // Submit card: built from the demo profile, like the API (no work status, no private numbers).
  http.get("/api/v1/me/bench-card", () => {
    const name = [contact.first_name, contact.last_name].filter(Boolean).join(" ") || null;
    const place = [contact.city, contact.state].filter(Boolean).join(", ") || null;
    return HttpResponse.json({
      name,
      title: contact.current_title ?? preferences?.titles?.[0] ?? null,
      years_experience: contact.years_experience ?? null,
      work_status: null,
      available_from: null,
      notice: null,
      location: place,
      workplace: preferences?.workplace === "remote_only" ? "Remote only" : null,
      relocate: null,
      skills: (preferences?.skills ?? [])
        .slice(0, 8)
        .map((skill) => ({ skill, level: "mentioned" })),
      highlights: [],
      links: contact.linkedin_url ? [{ label: "LinkedIn", url: contact.linkedin_url }] : [],
      missing: [
        ...(name ? [] : ["your name"]),
        "your start date (answer bank)",
        "a confirmed story for a skill (Evidence)",
      ],
    });
  }),
  // Notes to send after a round: none in the demo.
  http.get("/api/v1/rounds/:id/drafts", () => HttpResponse.json({})),
  // Interview prep: a fixed demo plan that adds up to the time chosen; the API fills it from records.
  http.get("/api/v1/rounds/:id/prep", ({ request }) => {
    const minutes = Number(new URL(request.url).searchParams.get("minutes"));
    return HttpResponse.json({
      minutes,
      hidden: false,
      steps: [
        {
          minutes: minutes - 5,
          step: "Go through the likely questions",
          detail: "Note one real example from your own work for each.",
        },
        { minutes: 5, step: "Logistics", detail: "Check the time, the time zone and the link." },
      ],
      ask_them: ["What would I work on in the first month?"],
      skills: [
        { skill: "Spark", level: "proven" },
        { skill: "Airflow", level: "mentioned" },
      ],
      stories: [],
      say_for: minutes <= 10 ? "short" : minutes <= 30 ? "medium" : "long",
      notes: [],
      likely_questions: [
        {
          text: "Tell me about your work with Spark.",
          reason: "Because the posting asks for Spark.",
          source: "posting",
        },
      ],
    });
  }),
  // Take-home task check: the demo flags one fictional sign.
  http.post("/api/v1/rounds/:id/task-check", async ({ request }) => {
    const { text } = (await request.json()) as { text: string };
    const chat = /telegram/i.test(text);
    return HttpResponse.json({
      verdict: chat ? "careful" : "fine",
      line: chat
        ? "Be careful: this task shows signs of a scam. Do not spend time or share anything."
        : "No warning signs found in this task. Still read it with care.",
      signals: chat
        ? [
            {
              code: "chat_app",
              text: "Asks you to move the talk to a chat app.",
              quote: "Telegram",
            },
          ]
        : [],
    });
  }),
  // Counts before a delete: the demo counts its stories only.
  http.get("/api/v1/me/data-counts", () =>
    HttpResponse.json({
      items: evidence.length
        ? [
            {
              key: "evidence",
              label: evidence.length === 1 ? "story" : "stories",
              count: evidence.length,
            },
          ]
        : [],
    }),
  ),
  // Search exclude list: kept in this page only. (The demo search does not apply it.)
  http.get("/api/v1/search-excludes", () => HttpResponse.json({ items: searchExcludes })),
  http.post("/api/v1/search-excludes", async ({ request }) => {
    const body = (await request.json()) as { kind: string; value: string };
    const made = { id: crypto.randomUUID(), ...body, created_at: new Date().toISOString() };
    searchExcludes = [...searchExcludes, made];
    return HttpResponse.json(made, { status: 201 });
  }),
  http.delete("/api/v1/search-excludes/:id", ({ params }) => {
    searchExcludes = searchExcludes.filter((e) => e.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  // Events radar: the events added in this page, plus one found in a demo job post.
  http.get("/api/v1/events", () =>
    HttpResponse.json({
      items: [
        ...events,
        {
          id: null,
          title: "Hiring event: Senior Data Engineer",
          on: "2027-03-02",
          place: null,
          online: true,
          url: null,
          source: "job",
          source_text: "Job post: Senior Data Engineer",
          mail_id: null,
          job_id: null,
        },
      ],
    }),
  ),
  http.post("/api/v1/events", async ({ request }) => {
    const body = (await request.json()) as { on: string } & Record<string, unknown>;
    const made = {
      id: crypto.randomUUID(),
      place: null,
      online: false,
      url: null,
      ...body,
      source: "typed",
      source_text: "You added it",
      mail_id: null,
      job_id: null,
    };
    events = [...events, made].sort((a, b) => String(a.on).localeCompare(String(b.on)));
    return HttpResponse.json(made, { status: 201 });
  }),
  http.delete("/api/v1/events/:id", ({ params }) => {
    events = events.filter((e) => e.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  // Counter-offer draft: a fixed demo draft; the API builds it from the person's numbers.
  http.get("/api/v1/offers/:id/counter-draft", ({ request }) => {
    const ask = new URL(request.url).searchParams.get("ask") ?? "100";
    return HttpResponse.json({
      ask,
      tax_term: "c2c",
      period: "hour",
      floor: "90.00",
      floor_worked_out: false,
      reasons: ["Built nightly pipelines in Spark for 40 teams."],
      text: `Hello,\n\nThank you for the offer. I am glad to move forward.\n\nFor this role I am asking for $${ask}/hr C2C.\n\nHere is what I bring:\n- Built nightly pipelines in Spark for 40 teams.\n\nCan we agree on $${ask}/hr C2C?\n\nThank you,`,
      walk_away: "Private: your lowest is $90/hr C2C. Keep this number to yourself.",
    });
  }),
  http.get("/api/v1/career-paths", () =>
    HttpResponse.json({
      paths: [
        { path: "Data", stories: 2, jobs: 5 },
        { path: "Backend", stories: 1, jobs: 3 },
        { path: "Applied AI", stories: 0, jobs: 1 },
      ],
      best: "Data",
      sources: [
        { name: "O*NET OnLine: occupation details", url: "https://www.onetonline.org/" },
        { name: "BLS Occupational Outlook Handbook", url: "https://www.bls.gov/ooh/" },
      ],
    }),
  ),
  http.get("/api/v1/bridge-work", () =>
    HttpResponse.json({
      items: [
        {
          job: toCard(CONTRACT_JOB),
          why: "Contract, C2C, remote. Your work status (Green card) fits this job's terms: C2C.",
        },
      ],
      work_status_set: true,
      note: "Based on the work status you gave and the posting's own words. General information, not legal advice: check with your DSO or an immigration attorney.",
    }),
  ),
  http.post("/api/v1/insights/channels/plan", async ({ request }) => {
    channelPlan = ((await request.json()) as { shares: Record<string, number> }).shares;
    return HttpResponse.json(
      { shares: channelPlan, approved_at: new Date().toISOString() },
      { status: 201 },
    );
  }),
  // LinkedIn check: a fixed demo answer; the real API compares with the newest resume.
  http.post("/api/v1/linkedin-check", () =>
    HttpResponse.json({
      mismatches: ["LinkedIn lists Example Health; your resume does not name it."],
      linkedin_roles: 2,
      resume_roles: 2,
      note: "Rules only, no AI: dated job lines are compared by employer. Nothing you paste is stored. Advice only: change your resume or LinkedIn yourself.",
    }),
  ),
  // Case studies: kept in this page only; filled from the stories like the API.
  http.get("/api/v1/case-studies", () => HttpResponse.json({ items: caseStudies })),
  http.post("/api/v1/case-studies", async ({ request }) => {
    const body = (await request.json()) as { title: string; evidence_ids: string[] };
    const used = evidence.filter((e) => body.evidence_ids.includes(e.id));
    const now = new Date().toISOString();
    const study = {
      id: crypto.randomUUID(),
      title: body.title,
      problem: used.map((e) => e.situation).find(Boolean) ?? null,
      approach: null,
      built:
        used
          .map((e) => e.action ?? e.built)
          .filter(Boolean)
          .join("\n") || null,
      result:
        used
          .map((e) => e.result)
          .filter(Boolean)
          .join("\n") || null,
      learned: null,
      skills: [],
      url: null,
      evidence_ids: body.evidence_ids,
      version: 1,
      created_at: now,
      updated_at: now,
    };
    caseStudies.push(study);
    return HttpResponse.json(study, { status: 201 });
  }),
  http.delete("/api/v1/case-studies/:id", ({ params }) => {
    caseStudies = caseStudies.filter((c) => c.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  // Evidence bank: kept in this page only.
  http.get("/api/v1/evidence", () =>
    HttpResponse.json({
      items: evidence,
      proof: evidence.some((e) => e.verified)
        ? [{ skill: "Spark", level: "proven" }]
        : [{ skill: "Spark", level: "mentioned" }],
      drafts: evidence.filter((e) => !e.verified).length,
    }),
  ),
  http.post("/api/v1/evidence", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    const made = evidenceItem({ ...body, origin: "typed", verified: true });
    evidence.push(made);
    return HttpResponse.json(made, { status: 201 });
  }),
  http.post("/api/v1/evidence/import-resume", () => {
    evidence.push(
      evidenceItem({
        origin: "resume",
        verified: false,
        source_line: 4,
        action: "Built nightly pipelines in Spark for 40 teams.",
        where: "Example Bank",
      }),
    );
    return HttpResponse.json({
      made: 1,
      message: "1 draft made. Check them: none count until you confirm.",
    });
  }),
  http.get("/api/v1/evidence/interview", () =>
    HttpResponse.json({
      skills: evidence.some((e) => (e.skills as string[] | undefined)?.includes("Kafka"))
        ? []
        : [{ skill: "Kafka", jobs: 3, level: "mentioned" }],
      questions: [
        { key: "built", text: "What did you build or change with {skill}?", required: true },
        { key: "tools_how", text: "Which tools did you use, and how?", required: true },
        {
          key: "result",
          text: "What changed after? Give a number only if you know it.",
          required: true,
        },
        { key: "collaboration", text: "Who did you work with?", required: false },
        { key: "challenge", text: "What was hard, and how did you solve it?", required: false },
      ],
    }),
  ),
  http.post("/api/v1/evidence/interview", async ({ request }) => {
    const body = (await request.json()) as Record<string, string>;
    const made = evidenceItem({
      origin: "typed",
      from_interview: true,
      verified: false,
      built: body.built,
      tools: [{ tool: body.skill, how_used: body.tools_how }],
      result: body.result,
      skills: [body.skill],
    });
    evidence.push(made);
    return HttpResponse.json(made, { status: 201 });
  }),
  // Project briefs: kept in this page only; one fixed template, like the API's data family.
  http.get("/api/v1/projects/briefs", () => HttpResponse.json({ items: briefs })),
  http.post("/api/v1/projects/briefs", async ({ request }) => {
    const { skill } = (await request.json()) as { skill: string };
    const now = new Date().toISOString();
    const made: DemoBrief = {
      id: crypto.randomUUID(),
      skill,
      status: "planned",
      goal: `Build a small data pipeline with ${skill} that loads a public data set and answers one question.`,
      steps: [
        "Pick a free public data set and write down the one question it should answer.",
        `Load the raw files with ${skill}, keeping the raw copy unchanged.`,
        "Write a short README: how to run it and one number it produced.",
      ],
      show: "A public repository with the pipeline and the README.",
      hours: 12,
      evidence_id: null,
      version: 1,
      created_at: now,
      updated_at: now,
    };
    briefs = [made, ...briefs];
    return HttpResponse.json(made, { status: 201 });
  }),
  http.patch("/api/v1/projects/briefs/:id", async ({ request, params }) => {
    const body = (await request.json()) as { status: string };
    briefs = briefs.map((b) =>
      b.id === params.id ? { ...b, status: body.status, version: b.version + 1 } : b,
    );
    return HttpResponse.json(briefs.find((b) => b.id === params.id));
  }),
  http.delete("/api/v1/projects/briefs/:id", ({ params }) => {
    briefs = briefs.filter((b) => b.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  http.post("/api/v1/projects/briefs/:id/done", async ({ request, params }) => {
    const body = (await request.json()) as Record<string, string>;
    const brief = briefs.find((b) => b.id === params.id);
    if (!brief) return new HttpResponse(null, { status: 404 });
    const story = evidenceItem({
      verified: false,
      from_interview: true,
      built: body.built,
      tools: [{ tool: brief.skill, how_used: body.tools_how }],
      result: body.result,
      skills: [brief.skill],
    });
    evidence.push(story);
    briefs = briefs.map((b) =>
      b.id === brief.id
        ? { ...b, status: "done", evidence_id: story.id, version: b.version + 1 }
        : b,
    );
    return HttpResponse.json(briefs.find((b) => b.id === brief.id));
  }),
  http.patch("/api/v1/evidence/:id", async ({ request, params }) => {
    const body = (await request.json()) as Record<string, unknown>;
    const at = evidence.findIndex((e) => e.id === params.id);
    const current = evidence[at];
    if (!current) return new HttpResponse(null, { status: 404 });
    const next = { ...current, ...body, version: current.version + 1 };
    evidence[at] = next;
    return HttpResponse.json(next);
  }),
  http.delete("/api/v1/evidence/:id", ({ params }) => {
    evidence = evidence.filter((e) => e.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  // Pasted job posts: a fixed demo answer; the API reads the post like vendor mail.
  http.post("/api/v1/pasted-jobs", async ({ request }) => {
    const body = (await request.json()) as { text: string };
    const title = /Role:\s*(.+)/i.exec(body.text)?.[1]?.trim();
    if (!title) {
      return HttpResponse.json({ error: { code: "no_job_found", message: "" } }, { status: 422 });
    }
    return HttpResponse.json(
      { job_id: "0193b0a0-0000-7000-8000-00000000a001", created: true, title },
      { status: 201 },
    );
  }),
  http.get("/api/v1/insights", ({ request }) => {
    const days = new URL(request.url).searchParams.get("days");
    return HttpResponse.json(
      days === "7" ? INSIGHTS[7] : days === "90" ? INSIGHTS[90] : INSIGHTS[30],
    );
  }),
  http.get("/api/v1/profiles", () => HttpResponse.json(profiles)),
  http.post("/api/v1/profiles/default/skills", async ({ request }) => {
    if (profiles.length === 0) {
      return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
    }
    const { skill } = (await request.json()) as SkillIn;
    if (!mySkills.some((s) => s.toLowerCase() === skill.toLowerCase()))
      mySkills = [...mySkills, skill];
    return HttpResponse.json({ skills: mySkills });
  }),
  http.post("/api/v1/profiles", () => {
    profiles = [PROFILE];
    return HttpResponse.json(PROFILE, { status: 201 });
  }),
  http.get("/api/v1/profiles/:id/preferences", () =>
    HttpResponse.json(
      preferences ?? {
        titles: [],
        places: [],
        workplace: null,
        employment_types: [],
        tax_terms: [],
        rate_floors: [],
        skills: [],
      },
    ),
  ),
  http.put("/api/v1/profiles/:id/preferences", async ({ request }) => {
    const body = (await request.json()) as PreferencesInput;
    preferences = {
      ...body,
      rate_floors: body.rate_floors?.map((f) => ({ ...f, amount: String(f.amount) })),
    };
    return HttpResponse.json(preferences);
  }),
  http.get("/api/v1/profiles/:id/contact", () => HttpResponse.json(contact)),
  http.put("/api/v1/profiles/:id/contact", async ({ request }) => {
    contact = (await request.json()) as ContactDetails;
    return HttpResponse.json(contact);
  }),
  // One resume, so a job's "Tailor my resume" can be tried here.
  http.get("/api/v1/resumes", () => HttpResponse.json([makeResume()])),
  http.get("/api/v1/resumes/warnings", () => HttpResponse.json([])),
  http.get("/api/v1/resumes/date-checks", () => HttpResponse.json({ items: [], more: 0 })),
  http.get("/api/v1/resumes/background-check-sheet", () =>
    // The demo resume exists, so the sheet says "no dated jobs", not "no resume" (the card above shows one).
    HttpResponse.json({ resume_id: makeResume().id, periods: [], warnings: [], more_lines: false }),
  ),
  http.get("/api/v1/resumes/:id/lines", () => HttpResponse.json({ lines: makeDocument().lines })),
  // A fictional contractor entry read from the demo resume, waiting for the person to confirm.
  http.get("/api/v1/resumes/:id/engagements", () =>
    HttpResponse.json({
      items: [
        {
          line: 4,
          employer_of_record: null,
          client: { value: "Client A Bank", line: 4 },
          vendor: { value: "Vendor Y Staffing", line: 4 },
          implementation_partner: null,
          tax_type: null,
          environment_tools: [{ value: "Python", line: 6 }],
          confirmed: null,
        },
      ],
    }),
  ),
  ...tailorApi().handlers,
  http.get("/api/v1/profiles/:id/answers", () =>
    HttpResponse.json({ items: [...answers.values()].sort((a, b) => a.key.localeCompare(b.key)) }),
  ),
  http.put("/api/v1/profiles/:id/answers/:key", async ({ params, request }) => {
    const key = String(params.key);
    const body = (await request.json()) as AnswerIn;
    const info = ANSWER_KEYS[key] ?? { kind: "number", legal: false };
    if (info.legal && !body.consent) {
      return HttpResponse.json(
        { error: { code: "consent_required", message: "", details: { field: "consent" } } },
        { status: 422 },
      );
    }
    const answer: AnswerOut = {
      key,
      kind: info.kind,
      legal: info.legal,
      answer: body.answer,
      question_text_example: body.question_text_example ?? null,
      source: "user",
      version: (answers.get(key)?.version ?? 0) + 1,
      updated_at: new Date().toISOString(),
    };
    answers.set(key, answer);
    return HttpResponse.json(answer);
  }),
  http.delete("/api/v1/profiles/:id/answers/:key", ({ params }) => {
    answers.delete(String(params.key));
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/v1/resumes", () => HttpResponse.json([])),
  // EEO questions: "always decline" unless changed (kept in this page only).
  http.get("/api/v1/profiles/:profileId/eeo-policy", () =>
    HttpResponse.json({ share_policy: eeoPolicy }),
  ),
  http.put("/api/v1/profiles/:profileId/eeo-policy", async ({ request }) => {
    const body = (await request.json()) as { share_policy: string };
    eeoPolicy = body.share_policy;
    return HttpResponse.json({ share_policy: eeoPolicy });
  }),
  // "Help others fill forms": on unless turned off (kept in this page only).
  http.get("/api/v1/fill/question-map/sharing", () =>
    HttpResponse.json({
      share: fillSharing,
      disclosure:
        "Help others fill forms: share which saved-answer KEY fits a form question (never your answers; counted only when 10+ people agree)",
    }),
  ),
  http.put("/api/v1/fill/question-map/sharing", async ({ request }) => {
    fillSharing = ((await request.json()) as { share: boolean }).share;
    return HttpResponse.json({
      share: fillSharing,
      disclosure:
        "Help others fill forms: share which saved-answer KEY fits a form question (never your answers; counted only when 10+ people agree)",
    });
  }),
  http.get("/api/v1/usage", () => HttpResponse.json(usage)),
  http.get("/api/v1/usage/today", () => {
    const resets_at = "2026-12-12T00:00:00Z";
    return HttpResponse.json({
      items: [
        { key: "tailorings", label: "Tailorings", used: 2, limit: 5, resets_at },
        { key: "auto_applies", label: "Auto-applies", used: 0, limit: 10, resets_at },
        { key: "screening_answers", label: "Screening answers", used: 0, limit: 20, resets_at },
      ],
    });
  }),
  http.patch("/api/v1/usage", async ({ request }) => {
    usage.ai_paused = ((await request.json()) as { ai_paused: boolean }).ai_paused;
    return HttpResponse.json(usage);
  }),
  // Mocks cannot reach Google, so connecting Gmail is shown as not open to this person,
  // unless an e2e test turned on the fictional mailbox.
  http.get("/api/v1/mail/status", () =>
    HttpResponse.json({
      connected: MAIL_ON || PIPELINE,
      can_connect: false,
      provider: MAIL_ON || PIPELINE ? "google" : null,
      address: MAIL_ON || PIPELINE ? "ravi@example.com" : null,
      scopes: [],
      connected_at: null,
      last_sync_at: null,
      needs_reconnect: false,
      paused: false,
      still_looking_due: false,
      window_months: 24,
      check_every_minutes: 15,
      last_run: null,
      skip_streak: 0,
      reading_broken: false,
      keep_mail: "until_deleted",
      older_mail: null,
      auto_move: false,
      rejections_to_confirm: 10,
      rejections_warmup_total: 10,
      accuracy: { mails: 0, categories: [] },
      counts: MAIL_ON
        ? {
            messages: DEMO_MAIL.length,
            jobs: 0,
            by_category: [
              { category: "recruiter_outreach", messages: 2 },
              { category: "confirmation", messages: 1 },
            ],
          }
        : { messages: 0, jobs: 0, by_category: [] },
      unknown_share: null,
    }),
  ),
  http.post("/api/v1/mail/backfill", () => new HttpResponse(null, { status: 202 })),
  http.get("/api/v1/mail/messages", ({ request }) => {
    const category = new URL(request.url).searchParams.get("category");
    const items = PIPELINE
      ? PIPELINE_MAIL
      : MAIL_ON
        ? DEMO_MAIL.filter((m) => !category || m.category === category)
        : [];
    return HttpResponse.json({ items, next_cursor: null, muted_count: 0 });
  }),
  http.put("/api/v1/vendors/:key/screen", async ({ params, request }) => {
    const { answer } = (await request.json()) as { answer: "yes" | "no" | "later" };
    return HttpResponse.json({
      vendor_key: params.key,
      answer,
      answered_at: new Date().toISOString(),
      muted_until: null,
      ask_again_at: null,
    });
  }),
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
  http.get("/api/v1/mail/messages/:id", ({ params }) => {
    const mail = (PIPELINE ? PIPELINE_MAIL : DEMO_MAIL).find((m) => m.id === params.id);
    if (!mail || !(PIPELINE || MAIL_ON)) {
      return HttpResponse.json(
        { error: { code: "not_found", message: "No such mail." } },
        { status: 404 },
      );
    }
    return HttpResponse.json({ ...mail, body: `Hi Ravi,\n\n${mail.subject}.\n\nThanks, Sam` });
  }),
  http.put("/api/v1/mail/messages/:id/triage-override", async ({ params, request }) => {
    const { fine } = (await request.json()) as { fine: boolean };
    const mail = DEMO_MAIL.find((m) => m.id === params.id);
    if (!mail?.triage) {
      return HttpResponse.json(
        { error: { code: "not_found", message: "No such mail." } },
        { status: 404 },
      );
    }
    mail.triage = { ...mail.triage, overridden: fine };
    return HttpResponse.json(mail);
  }),
  http.get("/api/v1/sources/health", () => HttpResponse.json(boards)),
  http.post("/api/v1/admin/sources", async ({ request }) => {
    const { url, company, tier = "normal" } = (await request.json()) as SourceIn;
    const reader = url.includes("jobs.lever.co/") ? "lever" : null;
    if (!reader) {
      const error = { code: "validation_failed", message: "CareerOS cannot read that link yet." };
      return HttpResponse.json({ error }, { status: 422 });
    }
    const board: SourceHealth = {
      ...SOURCES[0]!,
      id: crypto.randomUUID(),
      company,
      reader,
      url,
      tier,
      jobs: 0,
      jobs_today: 0,
      last_read_at: null,
      last_checked_at: null,
    };
    boards = [...boards, board];
    suggestions = suggestions.filter((s) => s.url !== url);
    return HttpResponse.json(board, { status: 201 });
  }),
  http.patch("/api/v1/admin/sources/:id", async ({ params, request }) => {
    const { status, tier } = (await request.json()) as SourceUpdateIn;
    boards = boards.map((b) =>
      b.id !== params.id
        ? b
        : {
            ...b,
            tier: tier ?? b.tier,
            status: status === "paused" ? "paused" : status === "active" ? "ok" : b.status,
            fail_count: status === "active" ? 0 : b.fail_count,
          },
    );
    return HttpResponse.json(boards.find((b) => b.id === params.id));
  }),
  http.post("/api/v1/admin/sources/:id/check", ({ params }) => {
    const before = boards.find((b) => b.id === params.id);
    const now = new Date().toISOString();
    boards = boards.map((b) =>
      b.id === params.id
        ? { ...b, status: "ok", jobs: 12, last_error: null, last_checked_at: now }
        : b,
    );
    return HttpResponse.json(before, { status: 202 });
  }),
  http.get("/api/v1/admin/health", () => HttpResponse.json(SYSTEM_HEALTH)),
  http.get("/api/v1/admin/sources/suggestions", () => HttpResponse.json(suggestions)),
  http.post("/api/v1/admin/sources/suggestions/dismiss", async ({ request }) => {
    const { url } = (await request.json()) as DismissIn;
    suggestions = suggestions.filter((s) => s.url !== url);
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/v1/journal", () => HttpResponse.json({ items: journal, next_cursor: null })),
  http.post("/api/v1/journal", async ({ request }) => {
    const { text } = (await request.json()) as JournalEntryIn;
    const now = new Date().toISOString();
    const entry = { id: crypto.randomUUID(), text: text.trim(), created_at: now, updated_at: now };
    journal = [entry, ...journal];
    return HttpResponse.json(entry, { status: 201 });
  }),
  http.patch("/api/v1/journal/:id", async ({ request, params }) => {
    const { text } = (await request.json()) as JournalEntryIn;
    const now = new Date().toISOString();
    journal = journal.map((e) =>
      e.id === params.id ? { ...e, text: text.trim(), updated_at: now } : e,
    );
    const changed = journal.find((e) => e.id === params.id);
    return changed
      ? HttpResponse.json(changed)
      : HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
  }),
  http.delete("/api/v1/journal/:id", ({ params }) => {
    journal = journal.filter((e) => e.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  ...rounds.handlers,
  ...networkApi().handlers,
  // One contract on an application (the interview one in the pipeline demo), so its tab can be
  // checked without accepting an offer first.
  ...moneyApi([], [makeContract({ application_id: "0193b0a0-0000-7000-8000-00000000c009" })])
    .handlers,
  ...people.handlers,
  ...calls.handlers,
  ...moneyClockApi().handlers,
  ...referrals.handlers,
  ...autopilotApi().handlers,
  http.get("/api/v1/saved-searches", () => HttpResponse.json(searches)),
  http.post("/api/v1/saved-searches", async ({ request }) => {
    const body = (await request.json()) as SavedSearchIn;
    const search = makeSavedSearch({ ...body, id: crypto.randomUUID(), fast_lane: false });
    searches = [...searches, search];
    return HttpResponse.json(search, { status: 201 });
  }),
  http.patch("/api/v1/saved-searches/:id", async ({ request, params }) => {
    const patch = (await request.json()) as SavedSearchPatch;
    const current = searches.find((s) => s.id === params.id);
    if (!current)
      return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
    // The screens never send null, so the patch fits a saved search as it is.
    const next = { ...current, ...(patch as Partial<SavedSearchOut>) };
    searches = searches.map((s) => (s.id === current.id ? next : s));
    return HttpResponse.json(next);
  }),
  http.delete("/api/v1/saved-searches/:id", ({ params }) => {
    searches = searches.filter((s) => s.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  // Like the API: 204 for any token; here every alert stops.
  http.post("/api/v1/notifications/unsubscribe", () => {
    searches = searches.map((s) => ({ ...s, notify: false }));
    return new HttpResponse(null, { status: 204 });
  }),
);

function me(): MeOut {
  return {
    id: "0193b0a0-0000-7000-8000-000000000001",
    email: "ravi@example.com",
    name: "Ravi",
    role: ADMIN ? "admin" : "member",
    workspace_id: "0193b0a0-0000-7000-8000-000000000002",
    flags: { jobs: true, tracker: true, profile: true },
    needs_acceptance: !accepted,
    timezone,
    locale: "en-US",
    currency: "USD",
  };
}
