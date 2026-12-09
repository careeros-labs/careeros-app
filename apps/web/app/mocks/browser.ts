import type {
  AcceptanceIn,
  AnswerIn,
  AnswerOut,
  ApplicationCreateIn,
  ApplicationOut,
  ApplicationUpdateIn,
  ApplicationViewIn,
  ApplicationViewOut,
  BulkResult,
  BulkUpdateIn,
  ContactDetails,
  DismissIn,
  DeletionOut,
  ExportOut,
  FollowUpOut,
  FollowUpWaits,
  FindableIn,
  Health,
  JobCaptureIn,
  JournalEntryIn,
  JournalEntryOut,
  FitOut,
  JobDetail,
  MeOut,
  MeUpdateIn,
  PlanIn,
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
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";
import { setupWorker } from "msw/browser";

import { ANSWER_KEYS } from "../features/profile/answers";
import { applicationPage, makeApplication } from "./applications";
import { autopilotApi } from "./autopilot";
import { callsApi } from "./calls";
import { peopleApi } from "./contacts";
import { referralsApi } from "./referrals";
import { INSIGHTS } from "./insights";
import { moneyApi } from "./money";
import { networkApi } from "./network";
import { planApi } from "./plan";
import { PROFILE } from "./profile";
import { roundsApi } from "./rounds";
import { SOURCES, SUGGESTIONS, SYSTEM_HEALTH } from "./sources";
import { makeSavedSearch } from "./saved-searches";
import { makeEvent, timelineApi } from "./timeline";
import { makeToday } from "./today";
import { watchesApi } from "./watches";
import { CONTRACT_JOB, JOBS as TEST_JOBS, makeJob, searchPage, toCard } from "./jobs";

const JOBS = [...TEST_JOBS, CONTRACT_JOB];

// Saved jobs live only in this page's memory, so a reload starts empty.
const saved = new Map<string, ApplicationOut>();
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

let profiles: ProfileOut[] = [];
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
let timezone: string | null = null;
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
  http.get("/api/v1/auth/options", () => HttpResponse.json({ google: GOOGLE_ON })),
  http.get("/api/v1/me", () =>
    signedIn
      ? HttpResponse.json<MeOut>(me())
      : HttpResponse.json({ error: { code: "unauthenticated", message: "" } }, { status: 401 }),
  ),
  // shortcut: any name is saved here; the real API accepts only real IANA zones.
  http.patch("/api/v1/me", async ({ request }) => {
    timezone = ((await request.json()) as MeUpdateIn).timezone;
    return HttpResponse.json<MeOut>(me());
  }),
  // shortcut: only the text and tax-term filters work here; the real API does the rest.
  http.get("/api/v1/jobs/search", ({ request }) => {
    const params = new URL(request.url).searchParams;
    const q = params.get("q")?.toLowerCase() ?? "";
    const terms = params.getAll("tax_terms");
    const onlyWatched = params.get("watched") === "true";
    const found = JOBS.map(withApplication).filter(
      (job) =>
        job.title.toLowerCase().includes(q) &&
        (terms.length === 0 || terms.some((t) => job.tax_terms.value?.some((v) => v === t))) &&
        (!onlyWatched || (job.watching ?? []).length > 0),
    );
    return HttpResponse.json(searchPage(found));
  }),
  // shortcut: like the API, a link alone answers not_built; pasted text makes a private job titled by its first line.
  http.post("/api/v1/jobs/capture", async ({ request }) => {
    const { url, text } = (await request.json()) as JobCaptureIn;
    const title = text
      ?.split("\n")
      .find((line) => line.trim())
      ?.trim();
    if (!title) {
      const error = { code: "not_built", message: "Reading pages is not built yet." };
      return HttpResponse.json({ error }, { status: 501 });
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
  // shortcut: new matches are the jobs the mock fit calls excellent; follow-ups and saved jobs stay empty.
  http.get("/api/v1/today", () => {
    const now = Date.now();
    const soon = rounds.rounds.filter(
      (r) => Date.parse(r.starts_at) > now && Date.parse(r.starts_at) < now + 7 * 86_400_000,
    );
    return HttpResponse.json(
      makeToday({
        new_matches: JOBS.map(withApplication)
          .filter((job) => job.fit?.label === "excellent" && !job.my_application)
          .slice(0, 5),
        interviews_soon: soon.flatMap((r) => {
          const job = [...saved.values()].find((a) => a.id === r.application_id)?.job;
          return job ? [{ ...r, job }] : [];
        }),
      }),
    );
  }),
  http.get("/api/v1/plan", () => HttpResponse.json(plan.get())),
  http.put("/api/v1/plan", async ({ request }) =>
    HttpResponse.json(plan.put((await request.json()) as PlanIn)),
  ),
  http.post("/api/v1/plan/findable", async ({ request }) =>
    HttpResponse.json(plan.findable((await request.json()) as FindableIn)),
  ),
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
  // Mocks cannot reach Google, so connecting Gmail is shown as not open to this person.
  http.get("/api/v1/mail/status", () =>
    HttpResponse.json({
      connected: false,
      can_connect: false,
      provider: null,
      address: null,
      scopes: [],
      connected_at: null,
      last_sync_at: null,
      needs_reconnect: false,
      paused: false,
      last_run: null,
      skip_streak: 0,
      reading_broken: false,
      counts: { messages: 0, jobs: 0, by_category: [] },
      auto_replies: { allowed: false, send_granted: false, types: [], hold_minutes: 10 },
    }),
  ),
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
  ...moneyApi().handlers,
  ...people.handlers,
  ...calls.handlers,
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
  };
}
