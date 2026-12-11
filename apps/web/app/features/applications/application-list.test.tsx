import type { ApplicationOut, FollowUpOut } from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { ApplicationsList, nextStep } from "./application-list";

afterEach(cleanup);

const NOW = new Date("2026-12-10T12:00:00Z");
const at = (stage: ApplicationOut["stage"], changed = "2026-12-08T12:00:00Z") =>
  makeApplication({ stage, stage_changed_at: changed });

function due(reason: FollowUpOut["reason"], dueOn = "2026-12-10"): FollowUpOut {
  const app = at("applied");
  return {
    application_id: app.id,
    due_on: dueOn,
    job: app.job,
    last_activity_at: "2026-12-01T12:00:00Z",
    reason,
    stage: "applied",
  };
}

describe("Next step", () => {
  it("f3_each_open_stage_says_the_next_step_and_why", () => {
    expect(nextStep(at("saved"), undefined, NOW)).toEqual({
      step: "Apply",
      reason: "Saved 2 days ago",
    });
    expect(
      nextStep(
        makeApplication({ stage: "applied", applied_at: "2026-12-05T12:00:00Z" }),
        undefined,
        NOW,
      ),
    ).toEqual({ step: "Wait for a reply", reason: "Applied Dec 5" });
    expect(nextStep(at("submitted_by_vendor"), undefined, NOW)).toEqual({
      step: "Wait for a reply",
      reason: "Submitted by vendor Dec 8",
    });
    expect(nextStep(at("interview"), undefined, NOW)).toEqual({
      step: "Prepare for the interview",
      reason: "Interview · marked Dec 8",
    });
    expect(nextStep(at("offer"), undefined, NOW).step).toBe("Decide on the offer");
    expect(nextStep(at("negotiating"), undefined, NOW).step).toBe("Agree the terms");
  });

  it("f3_a_due_follow_up_is_the_next_step_with_its_real_date", () => {
    expect(nextStep(at("applied"), due("follow_up"), NOW)).toEqual({
      step: "Follow up today",
      reason: "No reply since Dec 1",
    });
    expect(nextStep(at("applied"), due("follow_up", "2026-12-12"), NOW).step).toBe(
      "Follow up on Dec 12",
    );
    expect(nextStep(at("applied"), due("maybe_ghosted"), NOW)).toEqual({
      step: "Follow up, or set the stage to No reply",
      reason: "No reply since Dec 1",
    });
  });

  it("f3_a_row_under_the_follow_ups_panel_points_up_and_keeps_only_the_stage_fact", () => {
    // Said once: the panel above has the action and the date; the row gives the stage date instead.
    expect(nextStep(at("applied"), due("maybe_ghosted"), NOW, true)).toEqual({
      step: "See Follow-ups above",
      reason: "Applied Dec 8",
    });
    expect(nextStep(at("applied"), undefined, NOW, true).step).toBe("Wait for a reply");
  });

  it("f3_closed_says_closed_and_the_reason_with_its_date", () => {
    expect(nextStep(at("rejected"), undefined, NOW)).toEqual({
      step: "Closed",
      // The date is when the stage was set here (an import sets it on the import day).
      reason: "Not selected · marked Dec 8",
    });
    expect(nextStep(at("withdrawn"), undefined, NOW).reason).toBe("You withdrew · marked Dec 8");
    expect(nextStep(at("ghosted"), undefined, NOW).reason).toBe("No reply · marked Dec 8");
    expect(nextStep(at("accepted"), undefined, NOW).reason).toBe("Accepted · marked Dec 8");
  });
});

function list(items: ApplicationOut[], followUps: FollowUpOut[] = []) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ApplicationsList
          items={items}
          openHref={(id) => `?open=${id}`}
          followUps={followUps}
          panelShown={false}
          onMoved={() => {}}
          now={NOW}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Applications list", () => {
  it("f3_groups_rows_by_stage_in_pipeline_order_without_counts", () => {
    list([
      at("interview"),
      makeApplication({ id: "0193b0a0-0000-7000-8000-0000000000f2", stage: "saved" }),
      makeApplication({ id: "0193b0a0-0000-7000-8000-0000000000f3", stage: "applied" }),
    ]);
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(["Saved", "Applied", "Interview"]);
  });

  it("f3_the_stage_colour_sits_once_on_the_heading_and_the_row_shows_the_company_tile", () => {
    list([
      at("saved"),
      makeApplication({ id: "0193b0a0-0000-7000-8000-0000000000f4", stage: "rejected" }),
    ]);
    const [saved, closed] = screen.getAllByRole("heading", { level: 2 });
    expect(saved!.className).toContain("text-stage-saved");
    expect(closed!.className).toContain("text-neutral");
    expect(saved!.textContent).toBe("Saved");
    const row = screen.getAllByRole("listitem")[0]!;
    expect(row.querySelector("[aria-hidden]")?.textContent).toBe("AA");
    expect(row.innerHTML).not.toContain("text-stage-");
  });

  it("f3_a_row_shows_title_company_and_next_step_and_links_to_the_job", () => {
    list([at("saved")]);
    const row = screen.getByRole("listitem");
    expect(row.textContent).toContain("Senior Data Engineer");
    expect(row.textContent).toContain("Acme Analytics");
    expect(row.textContent).toContain("Next: Apply · Saved 2 days ago");
    expect(
      within(row)
        .getByRole("link", { name: /See the job/ })
        .getAttribute("href"),
    ).toBe("/jobs/0193b0a0-0000-7000-8000-00000000a001");
    expect(within(row).getByRole("combobox", { name: /Stage/ })).toBeTruthy();
  });

  it("f3_a_closed_row_is_grey_closed_never_red", () => {
    list([at("rejected")]);
    const row = screen.getByRole("listitem");
    const closed = within(row).getByText("Closed");
    expect(closed.className).toContain("text-neutral");
    expect(row.innerHTML).not.toContain("danger");
    expect(row.textContent).toContain("Not selected · marked Dec 8");
    expect(row.textContent).not.toContain("Next:");
  });

  it("f3_a_missing_company_says_so", () => {
    list([makeApplication({ job: { ...at("saved").job, company_name: null } })]);
    expect(screen.getByRole("listitem").textContent).toContain("Company not stated");
  });
});
