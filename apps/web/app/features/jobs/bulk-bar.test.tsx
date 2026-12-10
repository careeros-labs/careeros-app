import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { JOBS } from "../../mocks/jobs";
import { server } from "../../mocks/test-server";
import { BulkBar } from "./bulk-bar";

afterEach(cleanup);

const ids = JOBS.slice(0, 2).map((j) => j.id);

function bar(picked: string[] = ids, onClear = vi.fn<() => void>()) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <BulkBar picked={picked} onClear={onClear} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onClear;
}

describe("Bulk bar, v3", () => {
  it("v3_says_how_many_are_picked_and_offers_the_actions", () => {
    bar();
    expect(screen.getByText("2 jobs selected")).toBeTruthy();
    for (const name of ["Save", "Compare", "Hide", "Clear"]) {
      expect(screen.getByRole("button", { name })).toBeTruthy();
    }
  });

  it("v3_save_saves_each_picked_job_and_says_so", async () => {
    const saved: string[] = [];
    server.use(
      http.post("/api/v1/applications", async ({ request }) => {
        saved.push(((await request.json()) as { job_id: string }).job_id);
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    const onClear = bar();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved 2 jobs to Applications.")).toBeTruthy();
    expect(saved.sort()).toEqual([...ids].sort());
    expect(onClear).toHaveBeenCalled();
  });

  it("v3_hide_passes_each_job_and_says_where_to_find_them", async () => {
    const passed: string[] = [];
    server.use(
      http.post("/api/v1/jobs/:jobId/pass", ({ params }) => {
        passed.push(String(params.jobId));
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    bar();
    fireEvent.click(screen.getByRole("button", { name: "Hide" }));
    expect(await screen.findByText("Hid 2 jobs. Find them in Passed jobs.")).toBeTruthy();
    await waitFor(() => expect(passed.sort()).toEqual([...ids].sort()));
  });

  it("v3_compare_needs_two_to_four", () => {
    bar([ids[0]!]);
    expect(screen.getByRole("button", { name: "Compare" }).hasAttribute("disabled")).toBe(true);
  });

  it("v3_a_failed_save_says_how_many_were_kept", async () => {
    let n = 0;
    server.use(
      http.post("/api/v1/applications", () => {
        n += 1;
        return n === 1
          ? HttpResponse.json({}, { status: 201 })
          : HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 });
      }),
    );
    bar();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(
      await screen.findByText("Saved 1 of 2 jobs. The others could not be saved. Try again."),
    ).toBeTruthy();
  });
});
