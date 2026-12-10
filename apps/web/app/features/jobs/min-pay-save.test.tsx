import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, searchPage } from "../../mocks/jobs";
import { openJobs, searchReturns, server } from "./test-setup";

describe("Minimum pay and saved searches", () => {
  it("saves the search without the minimum pay, which saved searches do not keep", async () => {
    searchReturns(searchPage([]));
    const posted: { name: string; filters: object }[] = [];
    server.use(
      http.get("/api/v1/saved-searches", () => HttpResponse.json([])),
      http.post("/api/v1/saved-searches", async ({ request }) => {
        posted.push((await request.json()) as { name: string; filters: object });
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    openJobs("/jobs?q=python&min_rate=70&min_rate_unit=year");

    fireEvent.click(await screen.findByRole("button", { name: "Save this search" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]?.filters).toEqual({ q: "python" });
    expect(posted[0]?.name).toBe("python");
  });

  it("keeps the chosen unit before an amount is typed", async () => {
    searchReturns(searchPage(JOBS));
    openJobs("/jobs");
    fireEvent.click(await screen.findByRole("button", { name: /^Filters/ }));
    fireEvent.change(await screen.findByLabelText("Pay unit"), { target: { value: "year" } });
    await waitFor(() =>
      expect((screen.getByLabelText("Pay unit") as HTMLSelectElement).value).toBe("year"),
    );
  });
});
