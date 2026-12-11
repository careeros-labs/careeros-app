import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, JOB_RUBRIC, OPEN_TO_YOU_RULE, makeJob, searchPage } from "../../mocks/jobs";
import { openJobs, searchReturns, server } from "./test-setup";

// Fictional data only.
const [acme, lakeside, northwind] = JOBS as [(typeof JOBS)[0], (typeof JOBS)[0], (typeof JOBS)[0]];

function serve() {
  server.use(
    http.get("/api/v1/jobs/:id", ({ params }) =>
      HttpResponse.json(JOBS.find((job) => job.id === params.id) ?? makeJob()),
    ),
    http.get("/api/v1/jobs/:id/rubric", () => HttpResponse.json(JOB_RUBRIC)),
    http.get("/api/v1/network/vendors", () => HttpResponse.json({ items: [] })),
  );
  // Last, so /jobs/search is not taken for a job id.
  searchReturns(searchPage(JOBS));
}

function address() {
  return screen.getByRole("status", { name: "Address" }).textContent ?? "";
}

const pane = () => screen.findByRole("region", { name: "Job details" });

describe("Job detail (the owner's one pattern: the list slides narrow, the job fills the right)", () => {
  it("a card opens the job beside the narrow list, with the id in the address", async () => {
    serve();
    openJobs("/jobs?view=cards");
    fireEvent.click(await screen.findByRole("link", { name: `Details for ${lakeside.title}` }));
    const detail = await pane();
    expect(address()).toBe(`/jobs?view=cards&open=${lakeside.id}`);
    expect(await within(detail).findByRole("heading", { name: lakeside.title })).toBeTruthy();
    expect(within(detail).getByText("2 of 3")).toBeTruthy();
    const list = screen.getByRole("list", { name: "Jobs" });
    expect(within(list).getAllByRole("link")[1]!.getAttribute("aria-current")).toBe("true");
  });

  it("a table row opens the same pane, and Esc slides back", async () => {
    serve();
    openJobs("/jobs?view=table");
    const table = await screen.findByRole("table");
    fireEvent.click(within(table).getByRole("button", { name: `Open ${acme.title}` }));
    await pane();
    expect(address()).toBe(`/jobs?view=table&open=${acme.id}`);
    fireEvent.keyDown(document.body, { key: "Escape" });
    await waitFor(() => expect(address()).toBe("/jobs?view=table"));
  });

  it("an old ?job= link still opens the job", async () => {
    serve();
    openJobs(`/jobs?job=${northwind.id}`);
    expect(
      await within(await pane()).findByRole("heading", { name: northwind.title }),
    ).toBeTruthy();
  });

  it("the header keeps Apply, Tailor resume, Save and Pass in view", async () => {
    serve();
    openJobs(`/jobs?open=${acme.id}`);
    const detail = await pane();
    const apply = await within(detail).findByRole("link", { name: /^Apply/ });
    expect(apply.getAttribute("href")).toBe(acme.apply_url);
    expect(apply.getAttribute("target")).toBe("_blank");
    expect(within(detail).getByRole("link", { name: "Tailor resume" }).getAttribute("href")).toBe(
      `/jobs/${acme.id}#tailor-heading`,
    );
    expect(within(detail).getByRole("button", { name: `Save ${acme.title}` })).toBeTruthy();
    expect(within(detail).getByRole("button", { name: `Pass ${acme.title}` })).toBeTruthy();
  });

  it("Pass moves on to the next job with Undo, and Undo brings the job back", async () => {
    serve();
    const calls: string[] = [];
    server.use(
      http.post("/api/v1/jobs/:id/pass", ({ params }) => {
        calls.push(`pass ${params.id}`);
        return new HttpResponse(null, { status: 204 });
      }),
      http.delete("/api/v1/jobs/:id/pass", ({ params }) => {
        calls.push(`unpass ${params.id}`);
        return new HttpResponse(null, { status: 204 });
      }),
    );
    openJobs(`/jobs?open=${acme.id}`);
    const detail = await pane();
    fireEvent.click(await within(detail).findByRole("button", { name: `Pass ${acme.title}` }));
    await waitFor(() => expect(address()).toBe(`/jobs?open=${lakeside.id}`));
    expect(calls).toEqual([`pass ${acme.id}`]);
    expect(screen.getByText(`Passed ${acme.title}.`)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Undo/ }));
    await waitFor(() => expect(address()).toBe(`/jobs?open=${acme.id}`));
    expect(calls).toEqual([`pass ${acme.id}`, `unpass ${acme.id}`]);
  });

  it("Apply opens the employer's site and moves on, with Undo to come back", async () => {
    serve();
    openJobs(`/jobs?open=${acme.id}`);
    const detail = await pane();
    fireEvent.click(await within(detail).findByRole("link", { name: /^Apply/ }));
    await waitFor(() => expect(address()).toBe(`/jobs?open=${lakeside.id}`));
    expect(screen.getByText(`Opened the apply page for ${acme.title}.`)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Undo/ }));
    await waitFor(() => expect(address()).toBe(`/jobs?open=${acme.id}`));
  });

  it("the verdict says a strength, a risk and the next step, from real data only", async () => {
    serve();
    server.use(
      http.get(`/api/v1/jobs/${acme.id}`, () =>
        HttpResponse.json({
          ...acme,
          fit: {
            score: 70,
            label: "good",
            reasons: [
              { fact: "title", status: "check", text: "Add target titles to see a match." },
              { fact: "skills", status: "match", text: "Your skills match." },
              { fact: "workplace", status: "miss", text: "On-site; you asked for remote." },
            ],
          },
        }),
      ),
    );
    openJobs(`/jobs?open=${acme.id}`);
    const verdict = await within(await pane()).findByRole("list", { name: "Verdict" });
    expect(within(verdict).getByText("Your skills match.")).toBeTruthy();
    expect(within(verdict).getByText("On-site; you asked for remote.")).toBeTruthy();
    expect(within(verdict).getByText("Apply on the employer's site")).toBeTruthy();
    expect(within(verdict).queryByText(/Add target titles/)).toBeNull();
  });

  it("a job not open to you says why, and claims no strength", async () => {
    serve();
    server.use(
      http.get(`/api/v1/jobs/${acme.id}`, () =>
        HttpResponse.json({
          ...acme,
          fit: {
            score: 82,
            label: "good",
            reasons: [{ fact: "skills", status: "match", text: "Your skills match." }],
          },
          open_to_you: {
            ...OPEN_TO_YOU_RULE,
            state: "not_open",
            reason: "US citizens only",
            quote: "US citizens only",
          },
        }),
      ),
    );
    openJobs(`/jobs?open=${acme.id}`);
    const verdict = await within(await pane()).findByRole("list", { name: "Verdict" });
    expect(within(verdict).getByText("US citizens only")).toBeTruthy();
    expect(within(verdict).queryByText("Your skills match.")).toBeNull();
  });

  it("with no preferences it says so once, as a link", async () => {
    serve();
    openJobs(`/jobs?open=${acme.id}`);
    const detail = await pane();
    await within(detail).findByRole("heading", { level: 2, name: acme.title });
    const hint = { name: "Set your preferences to see how well jobs fit" };
    expect(within(detail).getAllByRole("link", hint)).toHaveLength(1);
    expect(within(detail).queryByText(/to see a match estimate/)).toBeNull();
  });

  it("the desktop close is labelled Close", async () => {
    serve();
    openJobs(`/jobs?open=${acme.id}`);
    expect(within(await pane()).getByRole("link", { name: "Close" })).toBeTruthy();
  });

  it("tabs: Overview, Requirements, Vendor and Description", async () => {
    serve();
    openJobs(`/jobs?open=${lakeside.id}`);
    const detail = await pane();
    const tabs = await within(detail).findAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual([
      "Overview",
      "Requirements",
      "Vendor",
      "Description",
    ]);
    expect(within(detail).getByRole("region", { name: "Contract facts" })).toBeTruthy();
    fireEvent.click(within(detail).getByRole("tab", { name: "Vendor" }));
    expect(within(detail).getByRole("region", { name: "Who pays whom" })).toBeTruthy();
    fireEvent.click(within(detail).getByRole("tab", { name: "Description" }));
    expect(within(detail).getByText(lakeside.description)).toBeTruthy();
  });

  it("on a phone the job is full screen with Back, and the list is hidden", async () => {
    const real = window.matchMedia;
    window.matchMedia = (query: string) =>
      Object.defineProperty(real.call(window, query), "matches", { value: false });
    try {
      serve();
      openJobs(`/jobs?open=${acme.id}`);
      const detail = await pane();
      expect(within(detail).getByRole("link", { name: "Back to jobs" })).toBeTruthy();
      expect(screen.queryByRole("list", { name: "Jobs" })).toBeNull();
    } finally {
      window.matchMedia = real;
    }
  });
});
