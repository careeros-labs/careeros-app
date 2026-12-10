import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOB_RUBRIC, makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const job = makeJob();

async function report(choices: object[] = [], top: object = { items: [], jobs_checked: 0 }) {
  server.use(
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)),
    http.get(`/api/v1/jobs/${job.id}/rubric`, () => HttpResponse.json(JOB_RUBRIC)),
    http.get(`/api/v1/jobs/${job.id}/gaps/actions`, () => HttpResponse.json({ items: choices })),
    http.get("/api/v1/gaps/top", () => HttpResponse.json(top)),
  );
  openJobs(`/jobs/${job.id}`);
  return screen.findByRole("region", { name: "What this job asks for" });
}

const row = (section: HTMLElement, name: string) =>
  within(section)
    .getAllByRole("listitem")
    .find((li) => li.textContent?.startsWith(name))!;

describe("Gap actions, CO-EVAL-06", () => {
  it("f3_learn_later_is_kept_and_shown_as_your_choice", async () => {
    const sent: unknown[] = [];
    server.use(
      http.post(`/api/v1/jobs/${job.id}/gaps/actions`, async ({ request }) => {
        const body = (await request.json()) as { name: string; action: string };
        sent.push(body);
        return HttpResponse.json({ ...body, at: "2026-12-10T12:00:00Z" }, { status: 201 });
      }),
    );
    const section = await report();
    fireEvent.click(
      within(row(section, "On-call ownership")).getByRole("button", { name: "Learn later" }),
    );
    await waitFor(() =>
      expect(sent).toEqual([{ name: "On-call ownership", action: "learn_later" }]),
    );
    expect(
      await within(row(section, "On-call ownership")).findByText("You said: learn later"),
    ).toBeTruthy();
  });

  it("f3_a_gap_you_said_is_not_for_you_says_so_and_offers_no_more_pushes", async () => {
    const section = await report([
      { name: "On-call ownership", action: "not_for_me", at: "2026-12-09T12:00:00Z" },
    ]);
    const oncall = row(section, "On-call ownership");
    expect(await within(oncall).findByText("You said: not for you")).toBeTruthy();
    expect(within(oncall).queryByRole("button", { name: "Make a project brief" })).toBeNull();
  });

  it("f3_not_for_me_can_be_changed_back_from_the_same_row", async () => {
    const sent: unknown[] = [];
    server.use(
      http.post(`/api/v1/jobs/${job.id}/gaps/actions`, async ({ request }) => {
        const body = (await request.json()) as { name: string; action: string };
        sent.push(body);
        return HttpResponse.json({ ...body, at: "2026-12-10T12:00:00Z" }, { status: 201 });
      }),
    );
    const section = await report([
      { name: "On-call ownership", action: "not_for_me", at: "2026-12-09T12:00:00Z" },
    ]);
    const oncall = row(section, "On-call ownership");
    // Leaving is never harder than joining: the newest choice wins, so one tap takes it back.
    fireEvent.click(await within(oncall).findByRole("button", { name: "Change to learn later" }));
    await waitFor(() =>
      expect(sent).toEqual([{ name: "On-call ownership", action: "learn_later" }]),
    );
    expect(await within(oncall).findByText("You said: learn later")).toBeTruthy();
  });

  it("f3_no_choice_buttons_on_proven_or_check_rows", async () => {
    const section = await report();
    expect(within(row(section, "Kafka")).queryByRole("button")).toBeNull();
    expect(within(row(section, "No visa sponsorship")).queryByRole("button")).toBeNull();
  });

  it("f3_top_gaps_across_your_jobs_with_real_counts", async () => {
    const section = await report([], {
      items: [
        { name: "Kafka", jobs: 7 },
        { name: "Spark", jobs: 3 },
      ],
      jobs_checked: 12,
    });
    const top = await within(section).findByRole("list", {
      name: /Across the 12 jobs you saved or applied to/,
    });
    expect(
      within(top)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["Kafka: missing in 7 of 12", "Spark: missing in 3 of 12"]);
  });

  it("f3_a_capped_top_gaps_count_says_it_is_the_newest_100", async () => {
    const section = await report([], { items: [{ name: "Kafka", jobs: 40 }], jobs_checked: 100 });
    expect(
      await within(section).findByRole("list", {
        name: /Across your 100 newest saved or applied jobs/,
      }),
    ).toBeTruthy();
  });

  it("f3_no_top_gaps_panel_when_there_are_none", async () => {
    const section = await report();
    await within(section).findAllByText(/must-have/);
    expect(within(section).queryByRole("list", { name: /Across/ })).toBeNull();
  });
});
