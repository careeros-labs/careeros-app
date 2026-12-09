import type { JobSearchOut, MeOut } from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import { createRoutesStub, useLocation } from "react-router";
import { afterAll, afterEach, beforeAll } from "vitest";

import { JobPage } from "./job-page";
import { JobsPage } from "./jobs-page";

// Fake API for the jobs tests; each test adds its own job handlers. Fictional data only.
const ravi: MeOut = {
  id: "0193b0a0-0000-7000-8000-000000000001",
  email: "ravi@example.com",
  name: "Ravi",
  role: "member",
  workspace_id: "0193b0a0-0000-7000-8000-000000000002",
  flags: { jobs: true, tracker: true },
};
export const server = setupServer(http.get("/api/v1/me", () => HttpResponse.json(ravi)));
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
});
afterAll(() => server.close());

function Url() {
  const { pathname, search } = useLocation();
  return <output aria-label="Address">{pathname + search}</output>;
}

/** The Jobs screens at `path`, with the address shown in an output called "Address". */
export function openJobs(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const Stub = createRoutesStub([
    {
      path: "/jobs",
      Component: () => (
        <>
          <JobsPage />
          <Url />
        </>
      ),
    },
    {
      path: "/jobs/:jobId",
      Component: () => (
        <>
          <JobPage />
          <Url />
        </>
      ),
    },
  ]);
  return render(
    <QueryClientProvider client={client}>
      <Stub initialEntries={[path]} />
    </QueryClientProvider>,
  );
}

/** Answers job searches with `pages` and records each search's query string. */
export function searchReturns(...pages: JobSearchOut[]) {
  const asked: URLSearchParams[] = [];
  server.use(
    http.get("/api/v1/jobs/search", ({ request }) => {
      const params = new URL(request.url).searchParams;
      asked.push(params);
      const cursor = params.get("cursor");
      return HttpResponse.json(pages[cursor ? Number(cursor) : 0]);
    }),
  );
  return asked;
}
