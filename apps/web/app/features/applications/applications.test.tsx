import type { ApplicationListOut, ApplicationOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { makeContract } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { ApplicationsPage } from "./applications-page";

const ravisJob = makeApplication();
const vendorJob = makeApplication({
  id: "0193b0a0-0000-7000-8000-0000000000f2",
  stage: "submitted_by_vendor",
  version: 1,
  job: {
    id: "0193b0a0-0000-7000-8000-00000000a002",
    title: "Java Backend Developer",
    company_name: "Lakeside Talent Partners",
    workplace: "hybrid",
  },
});

function open(path = "/applications?view=table") {
  return renderScreens({ "/applications": ApplicationsPage }, path);
}

function address() {
  return screen.getByRole("status", { name: "Address" }).textContent;
}

/** Lists `page` and records each list request's query string. */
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

type Patch = { id: string; ifMatch: string | null; stage: unknown };

/** Answers stage changes with `status` (200 returns the row at version + 1) and records each one. */
function patchAnswers(status: number) {
  const sent: Patch[] = [];
  server.use(
    http.patch("/api/v1/applications/:id", async ({ request, params }) => {
      const body = (await request.json()) as { stage: ApplicationOut["stage"] };
      const ifMatch = request.headers.get("If-Match");
      sent.push({ id: String(params.id), ifMatch, stage: body.stage });
      await delay(150);
      if (status !== 200) {
        const code = status === 409 ? "conflict" : "internal_error";
        return HttpResponse.json({ error: { code, message: "" } }, { status });
      }
      const version = Number(ifMatch?.replaceAll('"', "")) + 1;
      return HttpResponse.json(makeApplication({ ...ravisJob, stage: body.stage, version }));
    }),
  );
  return sent;
}

function stageSelect(title: string) {
  return screen.getByRole<HTMLSelectElement>("combobox", { name: `Stage for ${title}` });
}

// The key goes to the focused element, as in a browser.
function pressKey(key: string) {
  fireEvent.keyDown(document.activeElement ?? document.body, { key });
}

describe("Applications", () => {
  it("f3_opens_as_one_calm_list_grouped_by_stage_with_the_next_step", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    open("/applications");
    expect(await screen.findByRole("heading", { level: 2, name: "Saved" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Submitted by vendor" })).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByRole("button", { name: "List" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText(/Next: Apply · Saved/)).toBeTruthy();
    // A saved view keeps only table or board for now, and the page says so instead of a quiet swap.
    expect(screen.getByText("This view opens as a table for now")).toBeTruthy();
    // Columns change only the table.
    expect(screen.queryByRole("group", { name: "Columns" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    await waitFor(() => expect(address()).toBe("/applications?view=table"));
    expect(screen.queryByText("This view opens as a table for now")).toBeNull();
    expect(screen.getByRole("group", { name: "Columns" })).toBeTruthy();
  });

  it("shows saved applications in the table view", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    open();

    const table = await screen.findByRole("table");
    const rows = within(table).getAllByRole("row").slice(1);
    // Cell 0 is the row's select box.
    expect(rows.map((row) => within(row).getAllByRole("cell")[1]?.textContent)).toEqual([
      "Senior Data Engineer",
      "Java Backend Developer",
    ]);
    // The title opens the detail beside a narrow list (design v6); the job is one tab away.
    expect(
      within(rows[0]!)
        .getByRole("link", { name: /^Open / })
        .getAttribute("href"),
    ).toBe(`/applications?view=table&open=${ravisJob.id}`);
    expect(rows[0]!.textContent).toContain("Acme Analytics");
    expect(stageSelect("Senior Data Engineer").value).toBe("saved");
  });

  it("puts tab and view in the URL and keeps them after reload", async () => {
    const asked = listReturns(applicationPage([]));
    open("/applications");
    await screen.findByText("No applications yet. Save a job in Jobs and it shows up here.");
    expect(asked[0]?.getAll("stage")).toContain("negotiating");

    fireEvent.click(screen.getByRole("button", { name: "Closed" }));
    fireEvent.click(screen.getByRole("button", { name: "Board" }));

    await waitFor(() => expect(address()).toBe("/applications?tab=closed&view=board"));
    await waitFor(() =>
      expect(asked.at(-1)?.getAll("stage")).toEqual([
        "accepted",
        "rejected",
        "withdrawn",
        "ghosted",
      ]),
    );
    expect(await screen.findByText("Nothing closed yet.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Closed" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it("Closed says calmly that a no or silence is normal when one is there", async () => {
    listReturns(applicationPage([makeApplication({ stage: "rejected" })]));
    open("/applications?tab=closed");

    expect(
      await screen.findByText(
        "Silence or a no is normal, not a verdict. Many good applications get no answer.",
      ),
    ).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Find the next good match" }).getAttribute("href"),
    ).toBe("/jobs");
  });

  it("Closed has no calm line when only accepted or withdrawn jobs are there", async () => {
    listReturns(applicationPage([makeApplication({ stage: "withdrawn" })]));
    open("/applications?tab=closed");

    await screen.findByText("You withdrew · marked Dec 7");
    expect(screen.queryByText(/Silence or a no is normal/)).toBeNull();
  });

  it("stage change moves the row at once and shows Moved to … · Undo", async () => {
    listReturns(applicationPage([ravisJob]));
    const sent = patchAnswers(200);
    open();
    await screen.findByRole("table");

    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "interview" } });

    // The new stage shows while the server is still answering.
    await waitFor(() => expect(stageSelect("Senior Data Engineer").value).toBe("interview"));
    expect(screen.queryByText("Moved to Interview")).toBeNull();
    expect(await screen.findByText("Moved to Interview")).toBeTruthy();
    expect(sent).toEqual([{ id: ravisJob.id, ifMatch: '"3"', stage: "interview" }]);
  });

  it("J picks a row, A marks a saved one Applied and E moves to its Stage select", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    const sent = patchAnswers(200);
    open();
    await screen.findByRole("table");

    pressKey("j");
    expect(document.activeElement?.textContent).toBe("Senior Data Engineer");
    pressKey("a");
    expect(await screen.findByText("Moved to Applied")).toBeTruthy();
    expect(sent).toEqual([{ id: ravisJob.id, ifMatch: '"3"', stage: "applied" }]);

    // A works only on a saved job; E then hands the row to its Stage select.
    pressKey("j");
    pressKey("a");
    pressKey("e");
    expect(document.activeElement).toBe(stageSelect("Java Backend Developer"));
    expect(sent).toHaveLength(1);
  });

  it("Undo sends the old stage with the new version", async () => {
    listReturns(applicationPage([ravisJob]));
    const sent = patchAnswers(200);
    open();
    await screen.findByRole("table");
    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "applied" } });

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));

    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1]).toEqual({ id: ravisJob.id, ifMatch: '"4"', stage: "saved" });
  });

  it("a failed stage change puts the row back and says so", async () => {
    listReturns(applicationPage([ravisJob]));
    patchAnswers(500);
    open();
    await screen.findByRole("table");

    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "offer" } });

    expect(await screen.findByText("Could not change the stage. Try again.")).toBeTruthy();
    expect(stageSelect("Senior Data Engineer").value).toBe("saved");
  });

  it("a stage changed elsewhere says so and loads the list again", async () => {
    const asked = listReturns(applicationPage([ravisJob]));
    patchAnswers(409);
    open();
    await screen.findByRole("table");

    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "offer" } });

    expect(
      await screen.findByText("This changed in another tab or device. Reload to see the latest."),
    ).toBeTruthy();
    await waitFor(() => expect(asked).toHaveLength(2));
  });

  it("shows submitted_by_vendor and negotiating with plain words, and an unknown stage as Unknown", async () => {
    // A stage from a newer API that this client does not know yet.
    const odd = { ...ravisJob, stage: "teleported" } as unknown as ApplicationOut;
    listReturns(applicationPage([vendorJob, odd]));
    open();
    await screen.findByRole("table");

    const vendor = stageSelect("Java Backend Developer");
    expect(vendor.selectedOptions[0]?.textContent).toBe("Submitted by vendor");
    expect(within(vendor).getByRole("option", { name: "Negotiating" })).toBeTruthy();
    expect(stageSelect("Senior Data Engineer").selectedOptions[0]?.textContent).toBe("Unknown");
  });

  it("board view has a Stage select on every card (no drag-only action)", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    open("/applications?view=board");

    const saved = await screen.findByRole("region", { name: "Saved" });
    expect(
      within(saved).getByRole("combobox", { name: "Stage for Senior Data Engineer" }),
    ).toBeTruthy();
    const vendor = screen.getByRole("region", { name: "Submitted by vendor" });
    expect(
      within(vendor).getByRole("combobox", { name: "Stage for Java Backend Developer" }),
    ).toBeTruthy();
  });

  it("board explains Submitted by vendor and No reply in place", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    open("/applications?view=board");

    const button = await screen.findByRole("button", { name: "Submitted by vendor" });
    const meaning = document.getElementById(button.getAttribute("popovertarget") ?? "");
    expect(meaning?.textContent).toMatch(/^vendor: A staffing company/);

    fireEvent.click(screen.getByRole("button", { name: "Closed" }));
    const noReply = await screen.findByRole("button", { name: "No reply" });
    expect(noReply.getAttribute("popovertarget")).toBeTruthy();
  });

  it("says plainly when the account has no access to the list", async () => {
    server.use(
      http.get("/api/v1/applications", () =>
        HttpResponse.json({ error: { code: "csrf_failed", message: "" } }, { status: 403 }),
      ),
    );
    open();

    expect(await screen.findByText("You don't have access to this.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("a failed Undo keeps the toast and says so", async () => {
    listReturns(applicationPage([ravisJob]));
    let calls = 0;
    server.use(
      http.patch("/api/v1/applications/:id", async ({ request }) => {
        calls += 1;
        const body = (await request.json()) as { stage: ApplicationOut["stage"] };
        return calls === 1
          ? HttpResponse.json(makeApplication({ ...ravisJob, stage: body.stage, version: 4 }))
          : HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 });
      }),
    );
    open();
    await screen.findByRole("table");
    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "applied" } });

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));

    expect(await screen.findByText("Couldn't undo. Try again.")).toBeTruthy();
    expect(screen.getByText("Moved to Applied")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Undo" })).toBeTruthy();
  });

  /** A server that keeps one application and refuses an old version, like the real API. */
  function liveServer() {
    let current = ravisJob;
    let lists = 0;
    const sent: (string | null)[] = [];
    server.use(
      http.get("/api/v1/applications", async () => {
        lists += 1;
        // The reload after a change is slow, so the next change comes before it.
        if (lists > 1) await delay(300);
        return HttpResponse.json(applicationPage([current]));
      }),
      http.patch("/api/v1/applications/:id", async ({ request }) => {
        const ifMatch = request.headers.get("If-Match");
        sent.push(ifMatch);
        await delay(50);
        if (ifMatch !== `"${current.version}"`) {
          return HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
        }
        const body = (await request.json()) as { stage: ApplicationOut["stage"] };
        current = makeApplication({ ...current, stage: body.stage, version: current.version + 1 });
        return HttpResponse.json(current);
      }),
    );
    return sent;
  }

  it("a second quick stage change uses the version the server just gave", async () => {
    const sent = liveServer();
    open();
    await screen.findByRole("table");

    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "applied" } });
    expect(await screen.findByText("Moved to Applied")).toBeTruthy();
    await waitFor(() => expect(stageSelect("Senior Data Engineer").disabled).toBe(false));
    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "interview" } });

    expect(await screen.findByText("Moved to Interview")).toBeTruthy();
    expect(screen.queryByText(/changed in another tab/)).toBeNull();
    expect(sent).toEqual(['"3"', '"4"']);
  });

  it("the stage cannot change again while a change is saving", async () => {
    const sent = liveServer();
    open();
    await screen.findByRole("table");

    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "applied" } });
    await waitFor(() => expect(stageSelect("Senior Data Engineer").disabled).toBe(true));
    fireEvent.change(stageSelect("Senior Data Engineer"), { target: { value: "interview" } });

    expect(await screen.findByText("Moved to Applied")).toBeTruthy();
    expect(screen.queryByText(/changed in another tab/)).toBeNull();
    expect(sent).toEqual(['"3"']);
  });

  it("shows contract details as optional columns, read only for the rows on screen", async () => {
    listReturns(applicationPage([ravisJob, vendorJob]));
    const asked: string[][] = [];
    const contract = makeContract({ application_id: ravisJob.id, end_date: "2099-12-31" });
    server.use(
      http.get("/api/v1/contracts", ({ request }) => {
        // The unlinked-contracts section asks without application ids; only the column's asks count.
        const ids = new URL(request.url).searchParams.getAll("application_id");
        if (ids.length) asked.push(ids);
        return HttpResponse.json({ items: [contract], next_cursor: null });
      }),
    );
    open();
    await screen.findByRole("table");
    expect(screen.queryByRole("columnheader", { name: "Client" })).toBeNull();
    expect(asked).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Contract details" }));

    // The table is asked for in the address (#300); the contract switch keeps it.
    await waitFor(() => expect(address()).toBe("/applications?view=table&contract=1"));
    expect(await screen.findByRole("columnheader", { name: "Client" })).toBeTruthy();
    const row = screen.getByRole("row", { name: /Senior Data Engineer/ });
    await waitFor(() => expect(row.textContent).toContain("$85/hr C2C"));
    const days = Math.round(
      (Date.UTC(2099, 11, 31) - Date.parse(new Date().toISOString().slice(0, 10))) / 86_400_000,
    );
    expect(row.textContent).toContain("Example Bank");
    expect(row.textContent).toContain("31 Dec 2099");
    expect(row.textContent).toContain(`${days} days`);
    expect(screen.getByRole("row", { name: /Java Backend Developer/ }).textContent).not.toContain(
      "Example Bank",
    );
    expect(asked).toEqual([[ravisJob.id, vendorJob.id]]);
  });
});
