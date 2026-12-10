import type { BackgroundCheckSheetOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { BackgroundCheckSheet, WORK_NUMBER_URL } from "./background-check-sheet";

// Fictional names only.
const SHEET: BackgroundCheckSheetOut = {
  resume_id: "0193b0a0-0000-7000-8000-0000000000e1",
  periods: [
    {
      line: 3,
      role: { value: "Senior Data Engineer", line: 3, source: "resume" },
      dates: { value: "Jan 2024 - Present", line: 3, source: "resume" },
      employer_of_record: { value: "Ravi Tech LLC", line: 3, source: "resume" },
      pay_type: { value: "c2c", line: 3, source: "resume" },
      client: { value: "Example Bank", line: 4, source: "resume" },
      vendor: { value: "Apex LLC", line: 4, source: "resume" },
      date_checks: [],
    },
    {
      line: 6,
      role: { value: "Example Retail | Data Engineer", line: 6, source: "resume" },
      dates: { value: "Jan 2021 - Dec 2023", line: 6, source: "resume" },
      employer_of_record: null,
      pay_type: null,
      client: { value: "Example Retail", line: 6, source: "confirmed" },
      vendor: null,
      date_checks: ["overlap"],
    },
  ],
  more_lines: false,
  warnings: [
    {
      kind: "names_only_client",
      line: 6,
      message:
        "This line names only the client, Example Retail. Background checks usually list the company that paid you.",
    },
  ],
};

function sheetIs(body: BackgroundCheckSheetOut) {
  server.use(http.get("/api/v1/resumes/background-check-sheet", () => HttpResponse.json(body)));
  renderScreens({ "/me": BackgroundCheckSheet }, "/me");
}

afterEach(() => vi.restoreAllMocks());

describe("Background check sheet", () => {
  it("shows each job with its source line, the missing payer, the note and the date link", async () => {
    sheetIs(SHEET);
    const table = await screen.findByRole("table", { name: "Your jobs for a background check" });
    const [, bank, retail] = within(table).getAllByRole("row");
    for (const name of within(bank!).getAllByText("Ravi Tech LLC"))
      expect(name.tagName).toBe("BDI");
    expect(within(bank!).getByText("C2C, your own company")).toBeTruthy();
    expect(within(bank!).getAllByText("line 4")).toHaveLength(2);
    expect(within(retail!).getByText("line 6, you confirmed")).toBeTruthy();
    // Never guessed from the client.
    expect(within(retail!).getAllByText("not recorded: add who paid you")).toHaveLength(2);
    const dateLink = within(retail!).getByRole("link", { name: "See the date note" });
    expect(dateLink.getAttribute("href")).toBe("#resume-date-checks");
    expect(screen.getByText(/names only the client, Example Retail/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/\bfail|\breject/i);
  });

  it("copies a plain-text sheet with a gap for each missing value", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    sheetIs(SHEET);
    fireEvent.click(await screen.findByRole("button", { name: "Copy the sheet as text" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    expect(writeText.mock.calls[0]![0]).toBe(
      [
        "Jan 2024 - Present: Senior Data Engineer",
        "Employer of record (who paid me): Ravi Tech LLC (C2C, your own company)",
        "Client: Example Bank",
        "Vendor: Apex LLC",
        "Verification: HR at Ravi Tech LLC, [please fill: HR contact]",
        "",
        "Jan 2021 - Dec 2023: Example Retail | Data Engineer",
        "Employer of record (who paid me): [please fill: employer of record]",
        "Client: Example Retail",
        "Vendor: [please fill: vendor, or none]",
        "Verification: [please fill: employer of record], [please fill: HR contact]",
      ].join("\n"),
    );
    expect(await screen.findByText(/Copied\. Fill each/)).toBeTruthy();
  });

  it("links the person's own Work Number report in a new tab, never fetched", async () => {
    sheetIs(SHEET);
    const link = await screen.findByRole("link", { name: "The Work Number report" });
    expect(link.getAttribute("href")).toBe(WORK_NUMBER_URL);
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toContain("noopener noreferrer");
    expect(screen.getByText(/opens their site in a new tab/)).toBeTruthy();
  });

  it("says plainly when there is no resume yet", async () => {
    sheetIs({ resume_id: null, periods: [], warnings: [], more_lines: false });
    expect(await screen.findByText(/No resume yet/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Copy the sheet as text" })).toBeNull();
  });

  it("asks for the role when the line had only dates, and says when older jobs were not read", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const bare = { ...SHEET.periods[0]!, role: { value: "", line: 3, source: "resume" as const } };
    sheetIs({ ...SHEET, periods: [bare], warnings: [], more_lines: true });
    expect(
      await screen.findByText(/Only the first 400 lines of your resume were read/),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy the sheet as text" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    expect(writeText.mock.calls[0]![0]).toMatch(/^Jan 2024 - Present: \[please fill: role\]\n/);
  });

  it("says copy did not work when the browser has no clipboard", async () => {
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
    sheetIs(SHEET);
    fireEvent.click(await screen.findByRole("button", { name: "Copy the sheet as text" }));
    expect(await screen.findByText(/Copy did not work/)).toBeTruthy();
  });
});
