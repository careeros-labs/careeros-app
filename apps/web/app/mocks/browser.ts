import type {
  ApplicationCreateIn,
  ApplicationOut,
  ApplicationUpdateIn,
  Health,
  FitOut,
  JobDetail,
  MeOut,
  PreferencesInput,
  PreferencesOutput,
  ProfileOut,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";
import { setupWorker } from "msw/browser";

import { applicationPage, makeApplication } from "./applications";
import { PROFILE } from "./profile";
import { CONTRACT_JOB, JOBS as TEST_JOBS, searchPage } from "./jobs";

const JOBS = [...TEST_JOBS, CONTRACT_JOB];

// Saved jobs live only in this page's memory, so a reload starts empty.
const saved = new Map<string, ApplicationOut>();

let profiles: ProfileOut[] = [];
let preferences: PreferencesOutput | null = null;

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
  };
}

// Fake API for `VITE_API_MOCKS=1 pnpm dev` and the e2e tests. Fictional data only.
export const worker = setupWorker(
  http.get("/api/v1/health", () => HttpResponse.json<Health>({ status: "ok", version: "mock" })),
  http.get("/api/v1/me", () =>
    HttpResponse.json<MeOut>({
      id: "0193b0a0-0000-7000-8000-000000000001",
      email: "ravi@example.com",
      name: "Ravi",
      role: "member",
      workspace_id: "0193b0a0-0000-7000-8000-000000000002",
      flags: { jobs: true, tracker: true, profile: true },
      needs_acceptance: false,
    }),
  ),
  // shortcut: only the text and tax-term filters work here; the real API does the rest.
  http.get("/api/v1/jobs/search", ({ request }) => {
    const params = new URL(request.url).searchParams;
    const q = params.get("q")?.toLowerCase() ?? "";
    const terms = params.getAll("tax_terms");
    const found = JOBS.filter(
      (job) =>
        job.title.toLowerCase().includes(q) &&
        (terms.length === 0 || terms.some((t) => job.tax_terms.value?.some((v) => v === t))),
    );
    return HttpResponse.json(searchPage(found.map(withApplication)));
  }),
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
    const stages = new URL(request.url).searchParams.getAll("stage");
    const items = [...saved.values()].filter(
      (a) => stages.length === 0 || stages.includes(a.stage),
    );
    return HttpResponse.json(applicationPage(items));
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
    return HttpResponse.json(next);
  }),
  http.get("/api/v1/profiles", () => HttpResponse.json(profiles)),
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
  http.get("/api/v1/resumes", () => HttpResponse.json([])),
);
