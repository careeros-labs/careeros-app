import type { Health, MeOut } from "@careeros/api-client";
import { HttpResponse, http } from "msw";
import { setupWorker } from "msw/browser";

// Fake API for `VITE_API_MOCKS=1 pnpm dev` and the e2e smoke test. Fictional data only.
export const worker = setupWorker(
  http.get("/api/v1/health", () => HttpResponse.json<Health>({ status: "ok", version: "mock" })),
  http.get("/api/v1/me", () =>
    HttpResponse.json<MeOut>({
      id: "0193b0a0-0000-7000-8000-000000000001",
      email: "ravi@example.com",
      name: "Ravi",
      role: "member",
      workspace_id: "0193b0a0-0000-7000-8000-000000000002",
      flags: { jobs: true },
    }),
  ),
);
