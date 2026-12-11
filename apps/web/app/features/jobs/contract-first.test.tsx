import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, searchPage } from "../../mocks/jobs";
import { PREFERENCES, PROFILE } from "../../mocks/profile";
import { openJobs, searchReturns, server } from "./test-setup";

function saved(prefs: Partial<typeof PREFERENCES>) {
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () =>
      HttpResponse.json({ ...PREFERENCES, ...prefs }),
    ),
  );
}

describe("Jobs opens on my contract jobs", () => {
  it("starts from the saved job types and tax terms, with one removable chip", async () => {
    saved({ employment_types: ["contract", "contract_to_hire"], tax_terms: ["c2c", "w2"] });
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs");

    const chip = await screen.findByRole("button", { name: /My contract jobs/ });
    await waitFor(() =>
      expect(asked.at(-1)?.getAll("employment_type")).toEqual(["contract", "contract_to_hire"]),
    );
    expect(asked.at(-1)?.getAll("tax_terms")).toEqual(["c2c", "w2"]);
    expect(asked.some((p) => !p.has("employment_type"))).toBe(false);

    fireEvent.click(chip);
    await waitFor(() => expect(asked.at(-1)?.has("employment_type")).toBe(false));
    expect(asked.at(-1)?.has("tax_terms")).toBe(false);
    expect(screen.queryByRole("button", { name: /My contract jobs/ })).toBeNull();
  });

  it("has Full-time one click away", async () => {
    saved({});
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs");

    fireEvent.click(await screen.findByRole("button", { name: "Full-time" }));
    await waitFor(() => expect(asked.at(-1)?.getAll("employment_type")).toEqual(["full_time"]));
    expect(asked.at(-1)?.has("tax_terms")).toBe(false);
  });

  it("lets an address with filters win, and invents nothing without saved preferences", async () => {
    saved({});
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs?q=python");
    await screen.findByText("About 3 jobs");
    expect(screen.queryByRole("button", { name: /My contract jobs/ })).toBeNull();
    expect(asked.at(-1)?.has("employment_type")).toBe(false);
    expect(asked.at(-1)?.get("q")).toBe("python");
  });

  it("applies nothing when no types or terms are saved", async () => {
    saved({ employment_types: [], tax_terms: [] });
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    await screen.findByText("About 3 jobs");
    expect(screen.queryByRole("button", { name: /My contract jobs/ })).toBeNull();
    expect(asked.at(-1)?.has("tax_terms")).toBe(false);
  });
});

describe("Contract only / All toggle", () => {
  it("switches between contract jobs and every job in one click", async () => {
    saved({});
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs");

    fireEvent.click(await screen.findByRole("button", { name: "Contract only" }));
    await waitFor(() =>
      expect(asked.at(-1)?.getAll("employment_type")).toEqual(["contract", "contract_to_hire"]),
    );
    expect(screen.getByRole("button", { name: "Contract only" }).getAttribute("aria-pressed")).toBe(
      "true",
    );

    fireEvent.click(screen.getByRole("button", { name: "All" }));
    await waitFor(() => expect(asked.at(-1)?.has("employment_type")).toBe(false));
  });
});
