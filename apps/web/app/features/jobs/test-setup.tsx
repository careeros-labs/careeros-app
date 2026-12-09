import type { JobSearchOut } from "@careeros/api-client";
import { HttpResponse, http } from "msw";

import { renderScreens, server } from "../../mocks/test-server";
import { JobPage } from "./job-page";
import { JobsPage } from "./jobs-page";

export { server };

export function openJobs(path: string) {
  return renderScreens({ "/jobs": JobsPage, "/jobs/:jobId": JobPage }, path);
}

/** Answers job searches with `pages` (the cursor is the page number) and records each search. */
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
