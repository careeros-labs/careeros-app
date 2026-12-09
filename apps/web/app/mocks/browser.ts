import type {
  ApplicationCreateIn,
  ApplicationOut,
  ApplicationUpdateIn,
  Health,
  JobDetail,
  MeOut,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";
import { setupWorker } from "msw/browser";

import { applicationPage, makeApplication } from "./applications";
import { JOBS, searchPage } from "./jobs";

// Saved jobs live only in this page's memory, so a reload starts empty.
const saved = new Map<string, ApplicationOut>();

function withApplication(job: JobDetail): JobDetail {
  const application = saved.get(job.id);
  return {
    ...job,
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
      flags: { jobs: true, tracker: true },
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
      job: { id: job.id, title: job.title, company_name: job.company?.name ?? null },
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
);
