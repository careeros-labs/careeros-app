import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, searchPage } from "../../mocks/jobs";
import { PREFERENCES, PROFILE } from "../../mocks/profile";
import { openJobs, searchReturns, server } from "./test-setup";

// Ravi's C2C floor is $65/hr (PREFERENCES).
function withFloor() {
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
  );
}

describe("Minimum pay", () => {
  it("fills the box from the person's floor, which they can then edit", async () => {
    withFloor();
    const asked = searchReturns(searchPage(JOBS));
    openJobs("/jobs");

    // The amount box lives under Filters; the top row has "Above my floor".
    fireEvent.click(await screen.findByRole("button", { name: /^Filters/ }));
    fireEvent.click(await screen.findByRole("button", { name: "My floor $65/hr" }));
    await waitFor(() => expect(asked.at(-1)?.get("min_rate")).toBe("65"));
    expect(asked.at(-1)?.get("min_rate_unit")).toBeNull();
    expect((screen.getByLabelText("Minimum pay") as HTMLInputElement).value).toBe("65");

    fireEvent.change(screen.getByLabelText("Minimum pay"), { target: { value: "70" } });
    await waitFor(() => expect(asked.at(-1)?.get("min_rate")).toBe("70"));
  });

  it("says how many jobs it hides, and Show them stops hiding", async () => {
    const asked: URLSearchParams[] = [];
    server.use(
      http.get("/api/v1/jobs/search", ({ request }) => {
        const params = new URL(request.url).searchParams;
        const hidden = params.has("min_rate") ? 3 : 0;
        asked.push(params);
        return HttpResponse.json({ ...searchPage(JOBS), hidden_below_floor: hidden });
      }),
    );
    openJobs("/jobs?min_rate=70");

    expect(await screen.findByText(/Hiding 3 jobs below \$70\/hr/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show them" }));
    await waitFor(() => expect(screen.queryByText(/Hiding/)).toBeNull());
    expect(asked.at(-1)?.has("min_rate")).toBe(false);
  });

  it("sends the yearly unit and shows it in the line", async () => {
    server.use(
      http.get("/api/v1/jobs/search", () =>
        HttpResponse.json({ ...searchPage(JOBS), hidden_below_floor: 1 }),
      ),
    );
    openJobs("/jobs?min_rate=145600&min_rate_unit=year");
    expect(await screen.findByText(/Hiding 1 job below \$145,600\/yr/)).toBeTruthy();
  });

  it("says at least N when the list is cut at 1,000 matches, so the count is a lower bound", async () => {
    server.use(
      http.get("/api/v1/jobs/search", () =>
        HttpResponse.json({ ...searchPage(JOBS), approx_total: 1000, hidden_below_floor: 40 }),
      ),
    );
    openJobs("/jobs?min_rate=70");
    expect(await screen.findByText(/Hiding at least 40 jobs below \$70\/hr/)).toBeTruthy();
  });
});
