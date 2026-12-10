import type { MyApplication } from "@careeros/api-client";
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const APP_ID = "0193b0a0-0000-7000-8000-0000000000f7";

afterEach(() => vi.useRealTimers());

/** A job page whose save state lives here, like the API: POST saves, DELETE unsaves. */
function jobApi(start: MyApplication | null, unsaveAnswer: "ok" | "history" = "ok") {
  let mine = start;
  const job = makeJob();
  const unsaved: string[] = [];
  server.use(
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json({ ...job, my_application: mine })),
    http.post("/api/v1/applications", () => {
      mine = { id: APP_ID, stage: "saved" };
      return HttpResponse.json({ id: APP_ID, stage: "saved", version: 1 }, { status: 201 });
    }),
    http.delete("/api/v1/applications/:id", ({ params }) => {
      unsaved.push(String(params.id));
      if (unsaveAnswer === "history")
        return HttpResponse.json(
          { error: { code: "application_has_history", message: "", details: {}, request_id: "r" } },
          { status: 409 },
        );
      mine = null;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  openJobs(`/jobs/${job.id}`);
  return { job, unsaved };
}

describe("Unsave", () => {
  it("co_ai_07_save_offers_undo_and_undo_unsaves_it", async () => {
    const { job, unsaved } = jobApi(null);
    fireEvent.click(await screen.findByRole("button", { name: `Save ${job.title}` }));
    // The way to the saved job is there at once, beside the Undo.
    expect(await screen.findByRole("link", { name: "Open in Applications" })).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: `Undo save of ${job.title}` }));
    expect(await screen.findByRole("button", { name: `Save ${job.title}` })).toBeTruthy();
    expect(unsaved).toEqual([APP_ID]);
  });

  it("co_ai_07_the_undo_goes_away_after_10_seconds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { job } = jobApi(null);
    fireEvent.click(await screen.findByRole("button", { name: `Save ${job.title}` }));
    expect(await screen.findByRole("button", { name: `Undo save of ${job.title}` })).toBeTruthy();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: `Undo save of ${job.title}` })).toBeNull(),
    );
    expect(screen.getByRole("button", { name: `Unsave ${job.title}` })).toBeTruthy();
  });

  it("co_ai_07_a_saved_job_can_be_unsaved_later", async () => {
    const { job, unsaved } = jobApi({ id: APP_ID, stage: "saved" });
    fireEvent.click(await screen.findByRole("button", { name: `Unsave ${job.title}` }));
    expect(await screen.findByRole("button", { name: `Save ${job.title}` })).toBeTruthy();
    expect(unsaved).toEqual([APP_ID]);
  });

  it("co_trk_01_a_job_with_history_can_move_to_withdrawn_in_one_click", async () => {
    const { job } = jobApi({ id: APP_ID, stage: "saved" }, "history");
    const moved: { match: string | null; body: unknown }[] = [];
    server.use(
      http.get(`/api/v1/applications/${APP_ID}`, () =>
        HttpResponse.json({ id: APP_ID, stage: "saved", version: 3 }),
      ),
      http.patch(`/api/v1/applications/${APP_ID}`, async ({ request }) => {
        moved.push({ match: request.headers.get("If-Match"), body: await request.json() });
        return HttpResponse.json({ id: APP_ID, stage: "withdrawn", version: 4 });
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: `Unsave ${job.title}` }));
    fireEvent.click(await screen.findByRole("button", { name: `Move ${job.title} to Withdrawn` }));
    await waitFor(() => expect(moved).toEqual([{ match: '"3"', body: { stage: "withdrawn" } }]));
  });

  it("co_trk_01_a_job_with_history_says_why_it_stays", async () => {
    const { job } = jobApi({ id: APP_ID, stage: "saved" }, "history");
    fireEvent.click(await screen.findByRole("button", { name: `Unsave ${job.title}` }));
    expect(
      await screen.findByText(
        "This job has history now, so it stays in Applications. Move it to Withdrawn instead.",
      ),
    ).toBeTruthy();
  });

  it("co_trk_01_an_applied_job_has_no_unsave", async () => {
    const { job } = jobApi({ id: APP_ID, stage: "applied" });
    expect(await screen.findByRole("link", { name: "Open in Applications" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: `Unsave ${job.title}` })).toBeNull();
  });
});
