import type { ExcludeOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, searchPage } from "../../mocks/jobs";
import { openJobs, searchReturns, server } from "./test-setup";

// Fictional companies for the tests only.
const HIDDEN: ExcludeOut = {
  id: "0193b0a0-0000-7000-8000-0000000000a7",
  kind: "company",
  value: "Apex Staffing",
  created_at: "2026-12-10T12:00:00Z",
};

describe("Hidden from your search (CO-SRCH-05)", () => {
  it("adds a company to hide and shows one again", async () => {
    searchReturns(searchPage(JOBS));
    const sent: { what: string; body: unknown }[] = [];
    server.use(
      http.get("/api/v1/search-excludes", () => HttpResponse.json({ items: [HIDDEN] })),
      http.post("/api/v1/search-excludes", async ({ request }) => {
        sent.push({ what: "add", body: await request.json() });
        return HttpResponse.json(HIDDEN, { status: 201 });
      }),
      http.delete("/api/v1/search-excludes/:id", ({ params }) => {
        sent.push({ what: `delete ${params.id}`, body: null });
        return new HttpResponse(null, { status: 204 });
      }),
    );
    openJobs("/jobs");
    fireEvent.click(await screen.findByText("Hidden from your search (1)"));
    const list = screen.getByRole("list", { name: "Hidden companies and words" });
    expect(list.textContent).toContain("Company: Apex Staffing");

    const form = screen.getByRole("form", { name: "Hide a company or word" });
    fireEvent.change(within(form).getByLabelText("Hide a"), { target: { value: "keyword" } });
    fireEvent.change(within(form).getByLabelText("Name or word"), { target: { value: " Java " } });
    fireEvent.click(within(form).getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    fireEvent.click(within(list).getByRole("button", { name: "Show Apex Staffing again" }));

    await waitFor(() =>
      expect(sent).toEqual([
        { what: "add", body: { kind: "keyword", value: "Java" } },
        { what: `delete ${HIDDEN.id}`, body: null },
      ]),
    );
  });
});
