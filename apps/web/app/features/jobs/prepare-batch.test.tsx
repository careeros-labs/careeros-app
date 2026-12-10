import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, searchPage } from "../../mocks/jobs";
import { openJobs, searchReturns, server } from "./test-setup";

const [acme, lakeside] = JOBS as [(typeof JOBS)[0], (typeof JOBS)[0]];

function job(j: (typeof JOBS)[0]) {
  return {
    id: j.id,
    title: j.title,
    company_name: j.company?.name ?? null,
    apply_url: j.apply_url,
  };
}

const PREVIEW = {
  items: [
    { job: job(acme), will: "prepare", reason: "Use Open to apply myself." },
    {
      job: job(lakeside),
      will: "skip",
      reason: "Blocked: possible scam. Asks for a fee.",
    },
  ],
  to_type: 1,
  stopped: null,
  message: "Type 1 to prepare 1. Nothing is sent: each one waits in your review list.",
};

const run = (id: string) => ({
  id,
  state: "ready_for_you",
  reason: "Use Open to apply myself.",
  job: job(acme),
  undoable: false,
  version: 1,
  created_at: "2026-12-10T12:00:00Z",
  updated_at: "2026-12-10T12:00:00Z",
});

async function pickTwo() {
  searchReturns(searchPage(JOBS));
  openJobs("/jobs");
  fireEvent.click(await screen.findByRole("checkbox", { name: `Prepare ${acme.title}` }));
  fireEvent.click(screen.getByRole("checkbox", { name: `Prepare ${lakeside.title}` }));
}

describe("Prepare chosen jobs, CO-APP-06", () => {
  it("f3_picks_show_a_bar_and_the_preview_says_what_happens_to_each", async () => {
    const asked: unknown[] = [];
    server.use(
      http.post("/api/v1/autopilot/runs/prepare-selected/preview", async ({ request }) => {
        asked.push(await request.json());
        return HttpResponse.json(PREVIEW);
      }),
    );
    await pickTwo();
    expect(screen.getByText("2 jobs picked to prepare")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Review and prepare" }));
    const panel = await screen.findByRole("region", { name: "Prepare these jobs" });
    await waitFor(() => expect(asked).toEqual([{ job_ids: [acme.id, lakeside.id] }]));
    expect(within(panel).getByText(/possible scam/)).toBeTruthy();
    expect(within(panel).getByText(/Nothing is sent/)).toBeTruthy();
  });

  it("f3_prepares_only_after_the_count_is_typed_then_offers_undo", async () => {
    const sent: { body: unknown; key: string | null }[] = [];
    const undone: string[] = [];
    server.use(
      http.post("/api/v1/autopilot/runs/prepare-selected/preview", () =>
        HttpResponse.json(PREVIEW),
      ),
      http.post("/api/v1/autopilot/runs/prepare-selected", async ({ request }) => {
        sent.push({ body: await request.json(), key: request.headers.get("Idempotency-Key") });
        return HttpResponse.json({
          items: [run("0193b0a0-0000-7000-8000-0000000000r1")],
          stopped: null,
          message: "Prepared 1 job for you.",
        });
      }),
      http.post("/api/v1/autopilot/batches/:key/undo", ({ params }) => {
        undone.push(String(params.key));
        return HttpResponse.json({ items: [], stopped: null, message: "Took back 1 job." });
      }),
    );
    await pickTwo();
    fireEvent.click(screen.getByRole("button", { name: "Review and prepare" }));
    const panel = await screen.findByRole("region", { name: "Prepare these jobs" });
    const go = await within(panel).findByRole("button", { name: "Prepare 1" });
    expect(go.hasAttribute("disabled")).toBe(true);
    fireEvent.change(within(panel).getByRole("textbox", { name: "Type 1 to prepare 1" }), {
      target: { value: "2" },
    });
    expect(go.hasAttribute("disabled")).toBe(true);
    fireEvent.change(within(panel).getByRole("textbox", { name: "Type 1 to prepare 1" }), {
      target: { value: "1" },
    });
    fireEvent.click(go);
    expect(await within(panel).findByText("Prepared 1 job for you.")).toBeTruthy();
    expect(sent).toHaveLength(1);
    expect(sent[0]?.body).toEqual({ job_ids: [acme.id, lakeside.id], typed_count: 1 });
    expect(sent[0]?.key).toMatch(/^[0-9a-f-]{36}$/);
    expect(
      within(panel).getByRole("link", { name: "Open your review list" }).getAttribute("href"),
    ).toBe("/autopilot");
    fireEvent.click(within(panel).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undone).toEqual([sent[0]?.key]));
    expect(await within(panel).findByText("Took back 1 job.")).toBeTruthy();
  });

  it("f3_a_stopped_batch_says_why_and_offers_nothing_to_type", async () => {
    server.use(
      http.post("/api/v1/autopilot/runs/prepare-selected/preview", () =>
        HttpResponse.json({
          items: [],
          to_type: 0,
          stopped: "paused",
          message: "Autopilot is paused until 2026-12-12. Nothing new is prepared.",
        }),
      ),
    );
    await pickTwo();
    fireEvent.click(screen.getByRole("button", { name: "Review and prepare" }));
    const panel = await screen.findByRole("region", { name: "Prepare these jobs" });
    expect(await within(panel).findByText(/paused until/)).toBeTruthy();
    expect(within(panel).queryByRole("textbox")).toBeNull();
  });

  it("f3_a_still_looking_stop_links_to_where_it_is_answered", async () => {
    server.use(
      http.post("/api/v1/autopilot/runs/prepare-selected/preview", () =>
        HttpResponse.json({
          items: [],
          to_type: 0,
          stopped: "paused",
          message: "Still looking? Answer once, then CareerOS prepares again.",
          still_looking_due: true,
          legal_reconfirm_due: false,
        }),
      ),
    );
    await pickTwo();
    fireEvent.click(screen.getByRole("button", { name: "Review and prepare" }));
    const panel = await screen.findByRole("region", { name: "Prepare these jobs" });
    const link = await within(panel).findByRole("link", { name: "Answer it in Autopilot" });
    expect(link.getAttribute("href")).toBe("/autopilot");
  });

  it("f3_a_list_that_changed_since_the_preview_is_checked_again", async () => {
    let previews = 0;
    let prepares = 0;
    server.use(
      http.post("/api/v1/autopilot/runs/prepare-selected/preview", () => {
        previews += 1;
        return HttpResponse.json(PREVIEW);
      }),
      http.post("/api/v1/autopilot/runs/prepare-selected", () => {
        prepares += 1;
        return prepares === 1
          ? HttpResponse.json(
              { error: { code: "count_mismatch", message: "", details: { expected: 0 } } },
              { status: 422 },
            )
          : HttpResponse.json({ items: [], stopped: null, message: "Prepared 1 job for you." });
      }),
    );
    await pickTwo();
    fireEvent.click(screen.getByRole("button", { name: "Review and prepare" }));
    const panel = await screen.findByRole("region", { name: "Prepare these jobs" });
    const input = await within(panel).findByRole("textbox", { name: "Type 1 to prepare 1" });
    fireEvent.change(input, { target: { value: "1" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Prepare 1" }));
    expect(
      await within(panel).findByText("The list changed since you checked it. Check it again."),
    ).toBeTruthy();
    await waitFor(() => expect(previews).toBe(2));
    expect((within(panel).getByRole("textbox") as HTMLInputElement).value).toBe("");
    // Checked again and prepared: the old "changed" line goes away.
    fireEvent.change(within(panel).getByRole("textbox"), { target: { value: "1" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Prepare 1" }));
    expect(await within(panel).findByText("Prepared 1 job for you.")).toBeTruthy();
    expect(within(panel).queryByText(/The list changed/)).toBeNull();
  });
});
