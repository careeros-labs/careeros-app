import type { StoryCheckOut } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { StoryCheckPanel } from "./story-check";

// Fictional papers for one application.
const APP = "0193b0a0-0000-7000-8000-0000000000a1";
const ALL_GOOD: StoryCheckOut = {
  application_id: APP,
  all_consistent: true,
  differences: [],
  sources_read: ["vendor_mail", "rtr"],
  fields_compared: ["rate", "client"],
  not_checked: ["availability"],
};
const RATE_CUT: StoryCheckOut = {
  ...ALL_GOOD,
  all_consistent: false,
  differences: [
    {
      field: "rate",
      level: "differs",
      different_tax_terms: false,
      missing_in: [],
      values: [
        {
          source: "vendor_mail",
          vendor: "Meera Shah",
          value: "$70/hr",
          quote: "$70/hr C2C",
          at: "2026-12-03T15:00:00Z",
        },
        {
          source: "rtr",
          vendor: "Apex Staffing",
          value: "$65/hr",
          quote: "Rate per hour: 65.00",
          at: "2026-12-05T15:00:00Z",
        },
      ],
    },
    {
      field: "duration",
      level: "missing",
      different_tax_terms: false,
      missing_in: ["vendor_mail"],
      values: [
        {
          source: "rtr",
          vendor: "Apex Staffing",
          value: "6 months",
          quote: "6 months",
          at: "2026-12-05T15:00:00Z",
        },
      ],
    },
  ],
};

function open(answer: StoryCheckOut) {
  server.use(http.get("/api/v1/applications/:id/story-check", () => HttpResponse.json(answer)));
  return renderScreens({ "/": () => <StoryCheckPanel applicationId={APP} /> }, "/");
}

describe("Same story check", () => {
  it("names only the fields really compared when nothing differs", async () => {
    open(ALL_GOOD);
    expect(await screen.findByText(/No differences/)).toBeTruthy();
    expect(screen.getByText(/rate and end client/)).toBeTruthy();
    expect(screen.getByText(/Availability is not checked/)).toBeTruthy();
  });

  it("says nothing was compared when no field is on two papers", async () => {
    open({ ...ALL_GOOD, sources_read: ["offer", "contract"], fields_compared: [] });
    expect(await screen.findByText(/Nothing to compare yet/)).toBeTruthy();
    expect(screen.queryByText(/No differences/)).toBeNull();
  });

  it("shows a rate difference between two RTRs, though only one kind of paper was read", async () => {
    const [cut] = RATE_CUT.differences;
    if (!cut) throw new Error("RATE_CUT has a rate difference");
    open({
      ...RATE_CUT,
      sources_read: ["rtr"],
      fields_compared: ["rate"],
      differences: [
        {
          ...cut,
          values: cut.values.map((value, n) => ({
            ...value,
            source: "rtr",
            vendor: n ? "Apex Staffing" : "Blue Peak",
          })),
        },
      ],
    });
    const rate = await screen.findByRole("listitem", { name: "Rate differs" });
    expect(within(rate).getByText(/Blue Peak/)).toBeTruthy();
    expect(within(rate).getByText(/Apex Staffing/)).toBeTruthy();
    expect(screen.queryByText(/Nothing to compare yet/)).toBeNull();
  });

  it("lists each difference with the papers' own words and dates", async () => {
    open(RATE_CUT);
    const rate = await screen.findByRole("listitem", { name: "Rate differs" });
    expect(within(rate).getByText(/“\$70\/hr C2C”/)).toBeTruthy();
    expect(within(rate).getByText(/3 Dec 2026/)).toBeTruthy();
    expect(within(rate).getByText(/“Rate per hour: 65.00”/)).toBeTruthy();
    expect(within(rate).getByText(/Apex Staffing/)).toBeTruthy();
    const length = screen.getByRole("listitem", { name: "Length: not in every paper" });
    expect(within(length).getByText(/Not stated in the vendor's mail/)).toBeTruthy();
    expect(screen.queryByText(/No differences/)).toBeNull();
    expect(screen.getByText(/only a warning/)).toBeTruthy();
  });
});
