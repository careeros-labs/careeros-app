import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { makeJob } from "../../mocks/jobs";
import { makeVendor } from "../../mocks/network";
import { renderScreens, server } from "../../mocks/test-server";
import { makeEvent, makeFollowUp } from "../../mocks/timeline";
import { ApplicationsPage } from "./applications-page";

// Fictional data only.
const first = makeApplication({ stage: "applied", applied_at: "2026-12-01T09:00:00Z" });
const second = makeApplication({
  id: "0193b0a0-0000-7000-8000-0000000000f2",
  stage: "applied",
  version: 1,
  job: {
    id: "0193b0a0-0000-7000-8000-00000000a002",
    title: "Java Backend Developer",
    company_name: "Lakeside Talent Partners",
    workplace: "hybrid",
  },
});

function serve(items = [first, second]) {
  server.use(
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage(items))),
    http.get("/api/v1/applications/:id/timeline", () => HttpResponse.json({ items: [] })),
    http.get("/api/v1/jobs/:id", ({ params }) =>
      HttpResponse.json(makeJob({ id: String(params.id) })),
    ),
    http.get("/api/v1/network/vendors", () => HttpResponse.json({ items: [] })),
  );
}

function open(path: string) {
  return renderScreens({ "/applications": ApplicationsPage }, path);
}

function address() {
  return screen.getByRole("status", { name: "Address" }).textContent ?? "";
}

const detail = () => screen.findByRole("region", { name: "Application details" });

describe("Application detail (one pattern: the list slides narrow, the item fills the right)", () => {
  it("a title in the list opens the detail beside a narrow list, with the id in the address", async () => {
    serve();
    open("/applications");
    fireEvent.click(await screen.findByRole("link", { name: "Open Senior Data Engineer" }));
    const pane = await detail();
    expect(address()).toBe(`/applications?open=${first.id}`);
    expect(within(pane).getByRole("heading", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(within(pane).getByText("1 of 2")).toBeTruthy();
    const narrow = screen.getByRole("list", { name: "Applications" });
    const current = within(narrow).getByRole("link", { name: /^Senior Data Engineer/ });
    expect(current.getAttribute("aria-current")).toBe("true");
  });

  it("a card on the board opens the same detail", async () => {
    serve();
    open("/applications?view=board");
    fireEvent.click(await screen.findByRole("link", { name: "Open Java Backend Developer" }));
    expect(within(await detail()).getByText("2 of 2")).toBeTruthy();
    expect(address()).toBe(`/applications?view=board&open=${second.id}`);
  });

  it("Next, J and K move through the list; Esc and × slide back", async () => {
    serve();
    open(`/applications?open=${first.id}`);
    const pane = await detail();
    fireEvent.click(within(pane).getByRole("button", { name: "Next application" }));
    expect(address()).toBe(`/applications?open=${second.id}`);
    fireEvent.keyDown(document.body, { key: "k" });
    expect(address()).toBe(`/applications?open=${first.id}`);
    fireEvent.keyDown(document.body, { key: "j" });
    expect(address()).toBe(`/applications?open=${second.id}`);
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(address()).toBe("/applications");
    cleanup();
    open(`/applications?open=${first.id}`);
    fireEvent.click(within(await detail()).getByRole("link", { name: "Close the details" }));
    await waitFor(() => expect(address()).toBe("/applications"));
  });

  it("the verdict uses only real data: a fit match, the follow-up wait and the next step", async () => {
    serve();
    server.use(
      http.get("/api/v1/follow-ups", () => HttpResponse.json({ items: [makeFollowUp()] })),
      http.get("/api/v1/jobs/:id", () =>
        HttpResponse.json(
          makeJob({
            fit: {
              score: 80,
              label: "good",
              reasons: [
                { fact: "workplace", status: "miss", text: "On-site; you asked for remote." },
                { fact: "title", status: "match", text: "The title matches." },
              ],
            },
          }),
        ),
      ),
    );
    open(`/applications?open=${first.id}`);
    const verdict = within(await detail()).getByRole("list", { name: "Verdict" });
    expect(await within(verdict).findByText("The title matches.")).toBeTruthy();
    expect(within(verdict).getByText("No reply since Dec 1")).toBeTruthy();
    expect(within(verdict).getByText("Follow up today")).toBeTruthy();
    expect(within(verdict).getByRole("button", { name: "Draft follow-up" })).toBeTruthy();
  });

  it("the verdict keeps a real miss beside a due follow-up, and never a profile prompt", async () => {
    serve();
    server.use(
      http.get("/api/v1/follow-ups", () => HttpResponse.json({ items: [makeFollowUp()] })),
      http.get("/api/v1/jobs/:id", () =>
        HttpResponse.json(
          makeJob({
            fit: {
              score: 60,
              label: "fair",
              reasons: [
                { fact: "title", status: "check", text: "Add target titles to see a match." },
                { fact: "pay", status: "miss", text: "Pay is below your floor." },
              ],
            },
          }),
        ),
      ),
    );
    open(`/applications?open=${first.id}`);
    const verdict = within(await detail()).getByRole("list", { name: "Verdict" });
    expect(await within(verdict).findByText("Pay is below your floor.")).toBeTruthy();
    expect(within(verdict).getByText("No reply since Dec 1")).toBeTruthy();
    expect(within(verdict).queryByText(/Add target titles/)).toBeNull();
  });

  it("Draft follow-up shows a draft to copy; nothing is sent", async () => {
    serve();
    open(`/applications?open=${first.id}`);
    const pane = await detail();
    fireEvent.click(within(pane).getAllByRole("button", { name: "Draft follow-up" })[0]!);
    const draft = within(pane).getByRole("textbox", { name: "Follow-up draft" });
    expect((draft as HTMLTextAreaElement).value).toContain("Senior Data Engineer");
    expect((draft as HTMLTextAreaElement).value).toContain("Acme Analytics");
    expect(within(pane).getByText(/CareerOS never sends it/)).toBeTruthy();
  });

  it("tabs: Timeline first, then Job, Vendor and Notes, with arrow keys", async () => {
    serve();
    server.use(
      http.get("/api/v1/applications/:id/timeline", () =>
        HttpResponse.json({
          items: [
            makeEvent({
              id: "0193b0a0-0000-7000-8000-0000000000d2",
              note: "Asked about the rate.",
            }),
            makeEvent({
              id: "0193b0a0-0000-7000-8000-0000000000d3",
              type: "stage_changed",
              from_stage: "saved",
              to_stage: "applied",
            }),
          ],
        }),
      ),
      http.get("/api/v1/jobs/:id", () =>
        HttpResponse.json(
          makeJob({
            company: {
              id: "0193b0a0-0000-7000-8000-0000000000c9",
              name: "Arjun Staffing",
              kind: "staffing_agency",
              kind_quote: null,
            } as never,
          }),
        ),
      ),
      http.get("/api/v1/network/vendors", () =>
        HttpResponse.json({ items: [makeVendor({ name: "Arjun Staffing" })] }),
      ),
    );
    open(`/applications?open=${first.id}`);
    const pane = await detail();
    const tabs = within(pane).getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Timeline", "Job", "Vendor", "Notes"]);
    expect(tabs[0]!.getAttribute("aria-selected")).toBe("true");

    fireEvent.keyDown(tabs[0]!, { key: "ArrowRight" });
    const job = await within(pane).findByRole("tabpanel", { name: "Job" });
    expect(await within(job).findByText(/\$70–\$75\/hr/)).toBeTruthy();
    expect(within(job).getByRole("link", { name: "Open the full job" }).getAttribute("href")).toBe(
      `/jobs/${first.job.id}`,
    );

    fireEvent.click(within(pane).getByRole("tab", { name: "Vendor" }));
    const vendor = within(pane).getByRole("tabpanel", { name: "Vendor" });
    expect(await within(vendor).findByText(/0 RTRs · 0 of 0 submissions answered/)).toBeTruthy();

    fireEvent.click(within(pane).getByRole("tab", { name: "Notes" }));
    const notes = within(pane).getByRole("tabpanel", { name: "Notes" });
    expect(await within(notes).findByText("Asked about the rate.")).toBeTruthy();
    expect(within(notes).queryByText(/Applied/)).toBeNull();
  });

  it("another tab closes the open application", async () => {
    serve();
    open(`/applications?open=${first.id}`);
    await detail();
    fireEvent.click(screen.getByRole("button", { name: "Closed" }));
    expect(address()).toBe("/applications?tab=closed");
  });

  it("fetches an application that is not on the loaded page", async () => {
    serve([first]);
    const other = makeApplication({ ...second });
    server.use(http.get(`/api/v1/applications/${other.id}`, () => HttpResponse.json(other)));
    open(`/applications?open=${other.id}`);
    expect(
      await within(await detail()).findByRole("heading", { name: "Java Backend Developer" }),
    ).toBeTruthy();
  });

  it("on a phone the detail is full screen with Back, and the list is hidden", async () => {
    const real = window.matchMedia;
    window.matchMedia = (query: string) =>
      Object.defineProperty(real.call(window, query), "matches", { value: false });
    try {
      serve();
      open(`/applications?open=${first.id}`);
      const pane = await detail();
      expect(within(pane).getByRole("link", { name: "Back to applications" })).toBeTruthy();
      expect(screen.queryByRole("list", { name: "Applications" })).toBeNull();
    } finally {
      window.matchMedia = real;
    }
  });
});
