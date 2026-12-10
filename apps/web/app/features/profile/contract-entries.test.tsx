import type { EngagementIn, ResumeEngagementOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeResume } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { ResumesSection } from "./resumes-section";

// Fictional names only.
const resume = makeResume();
const DRAFT: ResumeEngagementOut = {
  line: 4,
  employer_of_record: null,
  client: { value: "Client A Bank", line: 4 },
  vendor: { value: "Vendor Y Staffing", line: 4 },
  implementation_partner: null,
  tax_type: null,
  environment_tools: [
    { value: "Python", line: 6 },
    { value: "Airflow", line: 6 },
  ],
  confirmed: null,
};

function entriesAre(items: ResumeEngagementOut[], status = 200) {
  const saved: { line: string; body: EngagementIn; ifMatch?: string | null }[] = [];
  server.use(
    http.get("/api/v1/resumes", () => HttpResponse.json([resume])),
    http.get(`/api/v1/resumes/${resume.id}/lines`, () =>
      HttpResponse.json({ lines: [{ n: 1, text: "Ravi" }] }),
    ),
    http.get(`/api/v1/resumes/${resume.id}/engagements`, () => HttpResponse.json({ items })),
    http.put(`/api/v1/resumes/${resume.id}/engagements/:line`, async ({ request, params }) => {
      const body = (await request.json()) as EngagementIn;
      saved.push({ line: String(params.line), body, ifMatch: request.headers.get("If-Match") });
      if (status >= 300) {
        return HttpResponse.json({ error: { code: "validation_failed", message: "" } }, { status });
      }
      const confirmed = { ...body, version: 1, confirmed_at: "2026-12-10T10:00:00Z" };
      return HttpResponse.json({ ...DRAFT, confirmed });
    }),
  );
  return saved;
}

async function openEntries() {
  renderScreens({ "/me": ResumesSection }, "/me");
  fireEvent.click(await screen.findByRole("button", { name: "Show lines of ravi-resume.pdf" }));
  return screen.findByRole("region", { name: "Contract details of ravi-resume.pdf" });
}

describe("Contract details from a resume (CO-PARSE-02)", () => {
  it("shows each draft with the line it came from, and confirms it with the person's fixes", async () => {
    const saved = entriesAre([DRAFT]);
    const region = await openEntries();
    const entry = await within(region).findByRole("group", { name: "Entry at line 4" });

    expect(within(entry).getByText("Draft: check each value")).toBeTruthy();
    expect((within(entry).getByLabelText("Client") as HTMLInputElement).value).toBe(
      "Client A Bank",
    );
    expect(within(entry).getAllByText("From line 4")).toHaveLength(2);
    // Never guessed: who pays you stays empty until the person says.
    const payer = within(entry).getByLabelText("Who pays you (employer of record)");
    expect((payer as HTMLInputElement).value).toBe("");

    fireEvent.change(payer, { target: { value: "Ravi Tech LLC" } });
    fireEvent.change(within(entry).getByLabelText("Tax type"), { target: { value: "c2c" } });
    fireEvent.click(within(entry).getByRole("button", { name: "Confirm" }));

    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]).toEqual({
      line: "4",
      ifMatch: null, // nothing confirmed yet
      body: {
        employer_of_record: "Ravi Tech LLC",
        client: "Client A Bank",
        vendor: "Vendor Y Staffing",
        implementation_partner: null,
        tax_type: "c2c",
        environment_tools: ["Python", "Airflow"],
      },
    });
    expect(await within(entry).findByText("Confirmed")).toBeTruthy();
    // Editing again after a save is not confirmed yet.
    fireEvent.change(within(entry).getByLabelText("Vendor"), { target: { value: "Vendor Q" } });
    expect(within(entry).getByText("Changed, not saved yet")).toBeTruthy();
  });

  it('ties each "From line" note to its field for screen readers', async () => {
    entriesAre([DRAFT]);
    const region = await openEntries();
    const entry = await within(region).findByRole("group", { name: "Entry at line 4" });
    const client = within(entry).getByLabelText("Client");
    const note = document.getElementById(client.getAttribute("aria-describedby") ?? "");
    expect(note?.textContent).toBe("From line 4");
    expect(
      within(entry)
        .getByLabelText("Who pays you (employer of record)")
        .hasAttribute("aria-describedby"),
    ).toBe(false);
  });

  it("sends the loaded version, and says so plainly when it was saved elsewhere", async () => {
    const confirmed = {
      employer_of_record: null,
      client: "Client A Bank",
      vendor: null,
      implementation_partner: null,
      tax_type: null,
      environment_tools: [],
      version: 3,
      confirmed_at: "2026-12-09T10:00:00Z",
    };
    const saved = entriesAre([{ ...DRAFT, confirmed }], 409);
    const region = await openEntries();
    const entry = await within(region).findByRole("group", { name: "Entry at line 4" });
    fireEvent.click(within(entry).getByRole("button", { name: "Save changes" }));
    expect((await within(entry).findByRole("alert")).textContent).toBe(
      "This was saved somewhere else at the same time. Reload the page, then save again.",
    );
    expect(saved[0]?.ifMatch).toBe('"3"');
  });

  it("shows what the person confirmed before, and saves changes", async () => {
    const confirmed = {
      employer_of_record: "Ravi Tech LLC",
      client: "Client A Bank NA",
      vendor: null,
      implementation_partner: null,
      tax_type: "c2c" as const,
      environment_tools: [],
      version: 2,
      confirmed_at: "2026-12-09T10:00:00Z",
    };
    entriesAre([{ ...DRAFT, confirmed }]);
    const region = await openEntries();
    const entry = await within(region).findByRole("group", { name: "Entry at line 4" });

    expect(within(entry).getByText("Confirmed")).toBeTruthy();
    expect((within(entry).getByLabelText("Client") as HTMLInputElement).value).toBe(
      "Client A Bank NA",
    );
    expect((within(entry).getByLabelText("Vendor") as HTMLInputElement).value).toBe("");
    expect(within(entry).getByRole("button", { name: "Save changes" })).toBeTruthy();
  });

  it("says when the resume names no contract details", async () => {
    entriesAre([]);
    const region = await openEntries();
    expect(
      await within(region).findByText(
        "No client, vendor or employer lines found. Nothing to check here.",
      ),
    ).toBeTruthy();
  });

  it("says plainly when a value is refused", async () => {
    entriesAre([DRAFT], 422);
    const region = await openEntries();
    const entry = await within(region).findByRole("group", { name: "Entry at line 4" });
    fireEvent.click(within(entry).getByRole("button", { name: "Confirm" }));
    expect((await within(entry).findByRole("alert")).textContent).toBe(
      "Could not save. Check the values (no account or ID numbers) and try again.",
    );
  });
});
