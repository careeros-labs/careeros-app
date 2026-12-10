import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, searchPage, OPEN_TO_YOU_RULE } from "../../mocks/jobs";
import { renderScreens } from "../../mocks/test-server";
import { ComparePage } from "./compare-page";
import { openJobs, searchReturns, server } from "./test-setup";

const [acme, lakeside, northwind] = JOBS as [(typeof JOBS)[0], (typeof JOBS)[0], (typeof JOBS)[0]];

function address() {
  return screen.getByRole("status", { name: "Address" }).textContent ?? "";
}

function jobsAnswer({ fail = false, slow = false } = {}) {
  server.use(
    http.get("/api/v1/jobs/:id", async ({ params }) => {
      if (slow) await delay(50);
      if (fail) return HttpResponse.json({ error: { code: "x", message: "" } }, { status: 500 });
      return HttpResponse.json(JOBS.find((job) => job.id === params.id));
    }),
  );
}

function openCompare(ids: string[]) {
  return renderScreens({ "/jobs/compare": ComparePage }, `/jobs/compare?ids=${ids.join(",")}`);
}

/** The cells of one row, by its heading. */
function row(name: string) {
  const heading = screen.getByRole("rowheader", { name });
  return within(heading.closest("tr")!)
    .getAllByRole("cell")
    .map((cell) => cell.textContent);
}

describe("Picking jobs to compare", () => {
  it("keeps the picks in the address and links to the comparison from 2 jobs", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    fireEvent.click(await screen.findByRole("checkbox", { name: `Compare ${acme.title}` }));
    expect(await screen.findByText("1 job picked to compare · pick 1 more")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Compare side by side" })).toBeNull();

    fireEvent.click(screen.getByRole("checkbox", { name: `Compare ${lakeside.title}` }));
    expect(await screen.findByText("2 jobs picked to compare")).toBeTruthy();
    expect(address()).toBe(`/jobs?compare=${acme.id}%2C${lakeside.id}`);
    expect(screen.getByRole("link", { name: "Compare side by side" }).getAttribute("href")).toBe(
      `/jobs/compare?ids=${acme.id},${lakeside.id}`,
    );

    fireEvent.click(screen.getByRole("button", { name: "Clear picks" }));
    expect(await screen.findByRole("checkbox", { name: `Compare ${acme.title}` })).toHaveProperty(
      "checked",
      false,
    );
    expect(address()).toBe("/jobs");
  });

  it("stops at 4 picks", async () => {
    const more = [
      ...JOBS,
      { ...acme, id: "x4", title: "Four" },
      { ...acme, id: "x5", title: "Five" },
    ];
    searchReturns(searchPage(more));
    openJobs(`/jobs?compare=${[acme.id, lakeside.id, northwind.id, "x4"].join(",")}`);
    expect(await screen.findByText("Five")).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Compare Four" })).toHaveProperty("checked", true);
    expect(screen.queryByRole("checkbox", { name: "Compare Five" })).toBeNull();
    expect(screen.getAllByText("4 jobs picked to compare", { selector: "span" })).toHaveLength(1);
  });
});

describe("Compare jobs", () => {
  it("asks for 2 to 4 jobs when fewer are picked", () => {
    openCompare([acme.id]);
    expect(screen.getByText(/Pick 2 to 4 jobs on/).textContent).toBe(
      "Pick 2 to 4 jobs on Jobs to compare them here.",
    );
  });

  it("says it is loading, then shows the jobs side by side with only stated facts", async () => {
    jobsAnswer({ slow: true });
    openCompare([acme.id, lakeside.id, acme.id]);
    expect(screen.getByText("Loading the jobs…")).toBeTruthy();
    const headers = await screen.findAllByRole("columnheader");
    expect(headers.map((h) => h.querySelector("bdi")?.textContent)).toEqual([
      undefined,
      acme.title,
      lakeside.title,
    ]);
    expect(row("Pay")[0]).toContain("$70–$75/hr · from the posting");
    expect(row("Pay")[1]).toBe("Pay not stated");
    expect(row("Tax terms")[1]).toBe("W2From the posting: “W2 only, no C2C”");
    expect(row("Warnings")[0]).toBe("None found");
    expect(row("Warnings")[1]).toContain("Be careful: Asks for a fee");
    expect(row("Work authorization")[0]).toBe("Not stated");
    expect(row("Work authorization")[1]).toContain("No visa sponsorship.");
    expect(row("Your stage")).toEqual(["Not saved", "Not saved"]);
  });

  it("shows no score for a job that is not open to you", async () => {
    const closed = {
      ...acme,
      fit: { score: 40, label: "low" as const, reasons: [] },
      open_to_you: {
        ...OPEN_TO_YOU_RULE,
        state: "not_open" as const,
        reason: "Limited.",
        quote: "US citizens only",
      },
    };
    server.use(
      http.get("/api/v1/jobs/:id", ({ params }) =>
        HttpResponse.json(
          params.id === acme.id ? closed : JOBS.find((job) => job.id === params.id),
        ),
      ),
    );
    openCompare([acme.id, lakeside.id]);
    await screen.findAllByRole("columnheader");
    expect(row("Fit")[0]).toBe("Not open to you: “US citizens only”");
  });

  it("removes a job from the comparison", async () => {
    jobsAnswer();
    openCompare([acme.id, lakeside.id, northwind.id]);
    fireEvent.click(
      await screen.findByRole("button", { name: `Remove ${northwind.title} from the comparison` }),
    );
    expect(address()).toBe(`/jobs/compare?ids=${acme.id}%2C${lakeside.id}`);
    expect(await screen.findAllByRole("columnheader")).toHaveLength(3);
  });

  it("explains a load error and tries again", async () => {
    jobsAnswer({ fail: true });
    openCompare([acme.id, lakeside.id]);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("These jobs could not be loaded.");
    jobsAnswer();
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("rowheader", { name: "Pay" })).toBeTruthy();
  });
});
