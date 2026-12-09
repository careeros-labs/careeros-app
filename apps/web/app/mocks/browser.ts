import type { Health } from "@careeros/api-client";
import { HttpResponse, http } from "msw";
import { setupWorker } from "msw/browser";

// Fake API for `VITE_API_MOCKS=1 pnpm dev` and the e2e smoke test. Fictional data only.
export const worker = setupWorker(
  http.get("/api/v1/health", () => HttpResponse.json<Health>({ status: "ok", version: "mock" })),
);
