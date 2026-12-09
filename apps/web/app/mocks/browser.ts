import type { Health, MeOut } from "@careeros/api-client";
import { HttpResponse, http } from "msw";
import { setupWorker } from "msw/browser";

import { JOBS, searchPage } from "./jobs";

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
    return HttpResponse.json(searchPage(found));
  }),
  http.get("/api/v1/jobs/:jobId", ({ params }) => {
    const job = JOBS.find((j) => j.id === params.jobId);
    return job
      ? HttpResponse.json(job)
      : HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
  }),
);
