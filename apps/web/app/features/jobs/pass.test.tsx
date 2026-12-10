import type { PassIn, PassedJobsOut } from "@careeros/api-client";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderScreens } from "../../mocks/test-server";
import { JOBS, searchPage, toCard } from "../../mocks/jobs";
import { PassedJobsPage } from "./passed-jobs-page";
import { openJobs, searchReturns, server } from "./test-setup";

const [acme, lakeside] = JOBS as [(typeof JOBS)[0], (typeof JOBS)[0]];

/** Records each pass and undo; the search answers without the passed jobs, like the API. */
function passApi() {
  const passed = new Map<string, PassIn>();
  const undone: string[] = [];
  server.use(
    http.post("/api/v1/jobs/:jobId/pass", async ({ params, request }) => {
      passed.set(String(params.jobId), (await request.json()) as PassIn);
      return new HttpResponse(null, { status: 204 });
    }),
    http.delete("/api/v1/jobs/:jobId/pass", ({ params }) => {
      passed.delete(String(params.jobId));
      undone.push(String(params.jobId));
      return new HttpResponse(null, { status: 204 });
    }),
    http.get("/api/v1/jobs/search", () =>
      HttpResponse.json(searchPage(JOBS.filter((job) => !passed.has(job.id)))),
    ),
  );
  return { passed, undone };
}

function jobItem(title: string) {
  const list = screen.getByRole("list", { name: "Jobs" });
  const row = within(list).getByText(title).closest("li");
  if (!row) throw new Error(`no row for ${title}`);
  return within(row);
}

afterEach(() => vi.useRealTimers());

describe("Pass", () => {
  it("asks why (optional), passes with the reason, offers Undo for 10 seconds, then hides the job", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = passApi();
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    fireEvent.click(
      jobItem(lakeside.title).getByRole("button", { name: `Pass ${lakeside.title}` }),
    );
    const why = screen.getByRole("group", { name: `Why is ${lakeside.title} not for you?` });
    // Keyboard friendly: the first choice has focus, so Tab and Enter are enough.
    expect(document.activeElement).toBe(within(why).getAllByRole("button")[0]);
    fireEvent.click(within(why).getByRole("button", { name: "No C2C" }));

    expect(await jobItem(lakeside.title).findByText("Passed · No C2C")).toBeTruthy();
    expect(api.passed.get(lakeside.id)).toEqual({ reason: "no_c2c" });
    const undo = jobItem(lakeside.title).getByRole("button", {
      name: `Undo pass on ${lakeside.title}`,
    });
    await waitFor(() => expect(document.activeElement).toBe(undo));

    await act(() => vi.advanceTimersByTimeAsync(10_000));
    await screen.findByText("About 2 jobs");
    expect(screen.queryByText(lakeside.title)).toBeNull();
  });

  it("undo within the 10 seconds keeps the job and shows Pass again", async () => {
    const api = passApi();
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");

    fireEvent.click(jobItem(acme.title).getByRole("button", { name: `Pass ${acme.title}` }));
    fireEvent.click(screen.getByRole("button", { name: "Just pass" }));
    const undo = await jobItem(acme.title).findByRole("button", {
      name: `Undo pass on ${acme.title}`,
    });
    expect(api.passed.get(acme.id)).toEqual({});
    fireEvent.click(undo);

    expect(
      await jobItem(acme.title).findByRole("button", { name: `Pass ${acme.title}` }),
    ).toBeTruthy();
    expect(api.undone).toEqual([acme.id]);
  });

  it("Escape closes the reason picker without passing and gives focus back", async () => {
    const api = passApi();
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");
    const pass = jobItem(acme.title).getByRole("button", { name: `Pass ${acme.title}` });

    fireEvent.click(pass);
    screen.getByRole("group", { name: `Why is ${acme.title} not for you?` });
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });

    const again = jobItem(acme.title).getByRole("button", { name: `Pass ${acme.title}` });
    expect(document.activeElement).toBe(again);
    expect(api.passed.size).toBe(0);
  });

  it("links to the passed jobs from the Jobs page", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    expect((await screen.findByRole("link", { name: "Passed jobs" })).getAttribute("href")).toBe(
      "/jobs/passed",
    );
  });
});

describe("Passed jobs", () => {
  function passedReturns(...pages: PassedJobsOut[]) {
    server.use(http.get("/api/v1/jobs/passed", () => HttpResponse.json(pages.shift() ?? pages[0])));
  }

  it("lists passed jobs with their reason, and Undo takes a job off the list", async () => {
    const passedCard = {
      ...toCard(acme),
      passed: { reason: "too_junior" as const, note: null, at: "2026-12-09T10:00:00Z" },
    };
    passedReturns({ items: [passedCard], next_cursor: null }, { items: [], next_cursor: null });
    const undone: string[] = [];
    server.use(
      http.delete("/api/v1/jobs/:jobId/pass", ({ params }) => {
        undone.push(String(params.jobId));
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderScreens({ "/jobs/passed": PassedJobsPage }, "/jobs/passed");

    const list = await screen.findByRole("list", { name: "Passed jobs" });
    expect(within(list).getByText("Passed · Too junior")).toBeTruthy();
    fireEvent.click(within(list).getByRole("button", { name: `Undo pass on ${acme.title}` }));

    expect(await screen.findByText(/You have not passed on any job/)).toBeTruthy();
    expect(undone).toEqual([acme.id]);
  });

  it("says what went wrong and retries", async () => {
    let calls = 0;
    server.use(
      http.get("/api/v1/jobs/passed", () =>
        calls++ === 0
          ? HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 })
          : HttpResponse.json({ items: [], next_cursor: null }),
      ),
    );
    renderScreens({ "/jobs/passed": PassedJobsPage }, "/jobs/passed");

    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/You have not passed on any job/)).toBeTruthy();
  });
});
