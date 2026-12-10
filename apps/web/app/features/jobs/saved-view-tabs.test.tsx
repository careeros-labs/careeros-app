import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { searchPage } from "../../mocks/jobs";
import { server } from "../../mocks/test-server";
import type { JobFilters } from "./filters";
import { SavedViewTabs } from "./saved-view-tabs";

afterEach(cleanup);

const SAVED = [
  {
    id: "0193b0a0-0000-7000-8000-0000000000s1",
    name: "Remote C2C",
    filters: { tax_terms: ["c2c"], workplace: ["remote"] },
    frequency: "daily",
    notify: false,
    fast_lane: false,
    created_at: "2026-12-01T00:00:00Z",
  },
  {
    id: "0193b0a0-0000-7000-8000-0000000000s2",
    name: "Spark",
    filters: { q: "spark" },
    frequency: "daily",
    notify: false,
    fast_lane: false,
    created_at: "2026-12-01T00:00:00Z",
  },
];

function tabs(current: JobFilters = {}) {
  const onPick = vi.fn<(filters: JobFilters) => void>();
  server.use(
    http.get("/api/v1/saved-searches", () => HttpResponse.json(SAVED)),
    http.get("/api/v1/jobs/search", ({ request }) => {
      const q = new URL(request.url).searchParams.get("q");
      return HttpResponse.json({ ...searchPage([]), approx_total: q === "spark" ? 3 : 12 });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <SavedViewTabs current={current} onPick={onPick} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onPick;
}

describe("Saved view tabs, v3", () => {
  it("v3_each_saved_search_is_a_tab_with_its_real_count", async () => {
    tabs();
    expect(await screen.findByRole("button", { name: "Remote C2C 12" })).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Spark 3" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "All jobs" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it("v3_a_tab_applies_its_filters_and_shows_as_chosen", async () => {
    const onPick = tabs({ q: "spark" });
    const spark = await screen.findByRole("button", { name: /^Spark/ });
    expect(spark.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(await screen.findByRole("button", { name: /^Remote C2C/ }));
    expect(onPick).toHaveBeenCalledWith({ tax_terms: ["c2c"], workplace: ["remote"] });
  });

  it("v3_no_saved_searches_means_no_tab_row", async () => {
    server.use(http.get("/api/v1/saved-searches", () => HttpResponse.json([])));
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <SavedViewTabs current={{}} onPick={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("button", { name: "All jobs" })).toBeNull();
  });
});
