import type { ApplicationListOut, BulkResult, BulkUpdateIn } from "@careeros/api-client";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { renderScreens, server } from "../../mocks/test-server";
import { ApplicationsPage } from "./applications-page";
import { summary, undoRequests } from "./bulk-bar";

const ravisJob = makeApplication();
const vendorJob = makeApplication({
  id: "0193b0a0-0000-7000-8000-0000000000f2",
  stage: "submitted_by_vendor",
  version: 1,
  tags: ["referral"],
  job: {
    id: "0193b0a0-0000-7000-8000-00000000a002",
    title: "Java Backend Developer",
    company_name: "Lakeside Talent Partners",
    workplace: "hybrid",
  },
});

function open(path = "/applications") {
  return renderScreens({ "/applications": ApplicationsPage }, path);
}

function address() {
  return screen.getByRole("status", { name: "Address" }).textContent;
}

function listReturns(page: ApplicationListOut) {
  const asked: URLSearchParams[] = [];
  server.use(
    http.get("/api/v1/applications", ({ request }) => {
      asked.push(new URL(request.url).searchParams);
      return HttpResponse.json(page);
    }),
  );
  return asked;
}

/** Answers each bulk call with `outcomes` (one per row, in order) and records the calls. */
function bulkAnswers(outcomes: BulkResult["outcome"][], status = 200) {
  const sent: BulkUpdateIn[] = [];
  server.use(
    http.post("/api/v1/applications/bulk", async ({ request }) => {
      const body = (await request.json()) as BulkUpdateIn;
      sent.push(body);
      await delay(50);
      if (status !== 200)
        return HttpResponse.json({ error: { code: "internal", message: "" } }, { status });
      const results = body.items.map((item, i) => {
        const outcome = outcomes[i] ?? "changed";
        const application =
          outcome === "changed"
            ? makeApplication({
                id: item.id,
                version: item.version + 1,
                stage: body.stage ?? "saved",
                archived_at: body.action === "archive" ? "2026-12-09T10:00:00Z" : null,
              })
            : null;
        return { id: item.id, outcome, application };
      });
      return HttpResponse.json({ results });
    }),
  );
  return sent;
}

async function selectBoth() {
  await screen.findByRole("table");
  fireEvent.click(screen.getByRole("checkbox", { name: "Select all shown" }));
  expect(screen.getByText("2 selected")).toBeTruthy();
}

describe("Applications bulk edit", () => {
  it("moves the selected rows with each row's version, then undoes each to its own stage", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    const sent = bulkAnswers([]);
    open();
    await selectBoth();
    fireEvent.change(screen.getByRole("combobox", { name: "Move to" }), {
      target: { value: "applied" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Move" }));

    expect(await screen.findByText("Moved 2 to Applied.")).toBeTruthy();
    expect(sent[0]).toEqual({
      action: "set_stage",
      stage: "applied",
      items: [
        { id: ravisJob.id, version: 3 },
        { id: vendorJob.id, version: 1 },
      ],
    });
    expect(screen.queryByText("2 selected")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(sent).toHaveLength(3));
    expect(sent.slice(1)).toEqual([
      { action: "set_stage", stage: "saved", items: [{ id: ravisJob.id, version: 4 }] },
      {
        action: "set_stage",
        stage: "submitted_by_vendor",
        items: [{ id: vendorJob.id, version: 2 }],
      },
    ]);
  });

  it("says which rows changed elsewhere, and undoes only the rows that changed", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    const sent = bulkAnswers(["changed", "conflict"]);
    open();
    await selectBoth();
    fireEvent.click(screen.getByRole("button", { name: "Archive" }));

    expect(
      await screen.findByText("Archived 1. 1 changed in another tab or device: reload to see it."),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1]).toEqual({
      action: "unarchive",
      items: [{ id: ravisJob.id, version: 4 }],
    });
  });

  it("adds a tag to the selected rows", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    const sent = bulkAnswers(["changed", "unchanged"]);
    open();
    await selectBoth();
    fireEvent.change(screen.getByRole("textbox", { name: "Tag" }), {
      target: { value: " referral " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add tag" }));

    expect(await screen.findByText("Tagged 1 “referral”. 1 was already so.")).toBeTruthy();
    expect(sent[0]?.action).toBe("add_tag");
    expect(sent[0]?.tag).toBe("referral");
  });

  it("says nothing changed when the whole call fails", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    bulkAnswers([], 500);
    open();
    await selectBoth();
    fireEvent.click(screen.getByRole("button", { name: "Archive" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Could not change them. Nothing was changed. Try again.",
    );
    expect(screen.getByText("2 selected")).toBeTruthy();
  });

  it("puts the tag, archived, order and columns in the address and asks the API for them", async () => {
    const asked = listReturns(applicationPage([vendorJob]));
    open();
    await screen.findByRole("table");
    fireEvent.change(screen.getByRole("textbox", { name: "Only the tag" }), {
      target: { value: "referral" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Filter" }));
    fireEvent.click(screen.getByRole("button", { name: "Archived" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Order" }), {
      target: { value: "changed_asc" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: "Company" }));

    await waitFor(() =>
      expect(address()).toBe(
        "/applications?tag=referral&archived=1&sort=changed_asc&cols=stage%2Cchanged%2Cinterviews%2Ctags",
      ),
    );
    await waitFor(() => expect(asked.at(-1)?.get("sort")).toBe("changed_asc"));
    expect(asked.at(-1)?.get("tag")).toBe("referral");
    expect(asked.at(-1)?.get("archived")).toBe("true");
    expect(screen.queryByRole("columnheader", { name: "Company" })).toBeNull();
    expect(screen.getByRole("cell", { name: "referral" })).toBeTruthy();
  });
});

describe("bulk words", () => {
  it("leaves Undo out when nothing changed", () => {
    const done = {
      request: { action: "archive" as const, items: [{ id: ravisJob.id, version: 3 }] },
      results: [{ id: ravisJob.id, outcome: "not_found" as const, application: null }],
      before: [ravisJob],
    };
    expect(undoRequests(done)).toEqual([]);
    expect(summary(done)).toBe("Archived 0. 1 is gone.");
  });
});
