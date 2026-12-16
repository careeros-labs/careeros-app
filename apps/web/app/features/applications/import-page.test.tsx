import type { ApplicationImportPreviewOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { ImportPage } from "./import-page";

const PREVIEW: ApplicationImportPreviewOut = {
  format: "spreadsheet",
  month_first_dates: false,
  headers: ["Company", "Client", "Role", "Status"],
  mapping: {
    company: "Company",
    title: "Role",
    link: null,
    stage: "Status",
    applied_on: null,
    notes: null,
  },
  rows: [
    {
      line: 2,
      action: "create",
      reason: null,
      company: "Example Bank",
      title: "Data Engineer",
      link: "https://jobs.example.com/1",
      stage: "interview",
      applied_on: "2026-11-02",
      notes: "Spoke to Lina",
    },
    {
      line: 3,
      action: "skip",
      reason: "already_tracked",
      company: "Example Health",
      title: "Analyst",
      link: null,
      stage: "applied",
      applied_on: null,
      notes: null,
    },
  ],
};

/** Answers previews with `status`; returns each preview's form fields and each import's body. */
function api(status = 200, answer: ApplicationImportPreviewOut = PREVIEW) {
  const previews: Record<string, string>[] = [];
  const imports: unknown[] = [];
  server.use(
    http.post("/api/v1/applications/import/preview", async ({ request }) => {
      const form = await request.formData();
      previews.push(
        Object.fromEntries(
          [...form.entries()].map(([key, value]) => [
            key,
            typeof value === "string" ? value : "file",
          ]),
        ),
      );
      return status === 200
        ? HttpResponse.json(answer)
        : HttpResponse.json({ error: { code: "x", message: "" } }, { status });
    }),
    http.post("/api/v1/applications/import", async ({ request }) => {
      imports.push(await request.json());
      return HttpResponse.json({ created: 1, skipped: 0 });
    }),
  );
  return { previews, imports };
}

function pick(file = new File(["Company,Role\n"], "tracker.csv", { type: "text/csv" })) {
  renderScreens({ "/applications/import": ImportPage }, "/applications/import");
  fireEvent.change(
    screen.getByLabelText("Spreadsheet (.csv or .xlsx, up to 2 MB) or LinkedIn .zip"),
    {
      target: { files: [file] },
    },
  );
}

describe("Import from a spreadsheet", () => {
  it("shows what each row would do and saves nothing yet", async () => {
    const { previews, imports } = api();
    pick();
    const table = await screen.findByRole("table");
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Row", "Company", "Job title", "Stage", "Applied on", "Result"]);
    const engineer = within(table).getByRole("row", { name: /Data Engineer/ });
    expect(within(engineer).getByText("Interview")).toBeTruthy();
    expect(within(engineer).getByText("Add")).toBeTruthy();
    const analyst = within(table).getByRole("row", { name: /Analyst/ });
    expect(within(analyst).getByText("Skip: already in your applications")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Import 1 application" })).toBeTruthy();
    expect(previews).toEqual([{ file: "file" }]);
    expect(imports).toEqual([]);
    expect(screen.queryByText(/This is your LinkedIn/)).toBeNull();
    expect(screen.queryByText(/month first/)).toBeNull();
  });

  it("names a LinkedIn Job Applications file and says dates were read month first", async () => {
    api(200, { ...PREVIEW, format: "linkedin", month_first_dates: true });
    pick();
    expect(await screen.findByText(/This is your LinkedIn Job Applications file/)).toBeTruthy();
    expect(screen.getByText(/Dates like 12\/5\/24 were read month first/)).toBeTruthy();
  });

  it("reads the file again with the column you choose", async () => {
    const { previews } = api();
    pick();
    const company = await screen.findByLabelText("Company");
    fireEvent.change(company, { target: { value: "Client" } });
    await screen.findByRole("table");
    await expect.poll(() => previews.length).toBe(2);
    expect(previews[1]).toEqual({
      file: "file",
      company: "Client",
      title: "Role",
      link: "-",
      stage: "Status",
      applied_on: "-",
      notes: "-",
    });
  });

  it("imports only the rows to add and says how many", async () => {
    const { imports } = api();
    pick();
    fireEvent.click(await screen.findByRole("button", { name: "Import 1 application" }));
    expect(await screen.findByText("Imported 1 application.")).toBeTruthy();
    expect(imports).toEqual([
      {
        rows: [
          {
            company: "Example Bank",
            title: "Data Engineer",
            link: "https://jobs.example.com/1",
            stage: "interview",
            applied_on: "2026-11-02",
            notes: "Spoke to Lina",
          },
        ],
      },
    ]);
    expect(screen.getByRole("link", { name: "Back to Applications" }).getAttribute("href")).toBe(
      "/applications",
    );
  });

  it("explains a file it cannot read, or one that is too big", async () => {
    const { previews } = api(415);
    pick();
    expect(
      await screen.findByText("Choose a .csv or .xlsx file, or the LinkedIn data .zip."),
    ).toBeTruthy();

    const big = new File(["x"], "big.csv", { type: "text/csv" });
    Object.defineProperty(big, "size", { value: 2_000_001 });
    fireEvent.change(
      screen.getByLabelText("Spreadsheet (.csv or .xlsx, up to 2 MB) or LinkedIn .zip"),
      {
        target: { files: [big] },
      },
    );
    expect(
      await screen.findByText(
        "The file is over 2 MB (a LinkedIn .zip over 50 MB) or has more than 2,000 rows. Split it first.",
      ),
    ).toBeTruthy();
    expect(previews).toHaveLength(1);
  });
});
