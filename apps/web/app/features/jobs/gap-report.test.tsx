import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOB_RUBRIC, makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const job = makeJob();

async function report(rubric: object = JOB_RUBRIC) {
  server.use(
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)),
    http.get(`/api/v1/jobs/${job.id}/rubric`, () => HttpResponse.json(rubric)),
  );
  openJobs(`/jobs/${job.id}`);
  return screen.findByRole("region", { name: "What this job asks for" });
}

const row = (section: HTMLElement, name: string) =>
  within(section)
    .getAllByRole("listitem")
    .find((li) => li.textContent?.startsWith(name))!;

describe("Gap report, CO-EVAL-06", () => {
  it("f3_counts_proven_must_haves_and_what_to_check_yourself", async () => {
    const section = await report();
    expect(section.textContent).toContain(
      "1 of 1 must-have you can prove is proven · 1 more must-have to check yourself",
    );
  });

  it("co_role_05_says_how_many_must_haves_are_still_missing_or_only_mentioned", async () => {
    const must = (name: string, proof: "proven" | "mentioned" | "none", stories = 0) => ({
      kind: "skill",
      name,
      need: "must",
      quote: `${name} required.`,
      why: null,
      proof,
      stories,
    });
    const section = await report({
      ...JOB_RUBRIC,
      priorities: [
        ...JOB_RUBRIC.priorities.filter((p) => p.name === "No visa sponsorship"),
        must("Kafka", "proven", 2),
        must("Airflow", "none"),
        must("Terraform", "none"),
        must("Python", "mentioned"),
      ],
    });
    // One home per count: proven + no proof yet + only mentioned = the must-haves you can prove.
    expect(section.textContent).toContain(
      "1 of 4 must-haves you can prove are proven · 2 with no proof yet · 1 mentioned on your resume, not proven yet · 1 more must-have to check yourself",
    );
  });

  it("f3_a_nice_to_have_you_cannot_prove_is_not_counted_as_a_must_have_to_check", async () => {
    const years = {
      kind: "years",
      name: "5 years",
      need: "nice",
      quote: "5 years is a plus.",
      why: null,
      proof: null,
      stories: 0,
    };
    const section = await report({
      ...JOB_RUBRIC,
      priorities: [...JOB_RUBRIC.priorities, years],
    });
    expect(section.textContent).toContain("· 1 more must-have to check yourself");
  });

  it("f3_sorts_check_then_missing_then_nice_to_have_then_proven", async () => {
    const section = await report();
    const names = within(section)
      .getAllByRole("listitem")
      .map((li) => li.textContent ?? "")
      .filter((text) => !text.startsWith("SQL") && !text.startsWith("Streaming"));
    expect(names.map((t) => t.split(":")[0])).toEqual([
      "No visa sponsorship",
      "On-call ownership",
      "Airflow",
      "Kafka",
    ]);
  });

  it("f3_work_status_points_to_the_page_s_own_answer_and_gives_no_second_verdict", async () => {
    const section = await report();
    const visa = row(section, "No visa sponsorship");
    const link = within(visa).getByRole("link", { name: /work status/i });
    expect(link.getAttribute("href")).toBe("#work-authorization");
    expect(within(visa).queryByRole("button")).toBeNull();
  });

  it("f3_a_missing_skill_offers_proof_or_a_project_brief_never_add_skill", async () => {
    const asked: unknown[] = [];
    server.use(
      http.post("/api/v1/projects/briefs", async ({ request }) => {
        asked.push(await request.json());
        return HttpResponse.json(
          { id: "0193b0a0-0000-7000-8000-0000000000e1", skill: "On-call ownership" },
          { status: 201 },
        );
      }),
    );
    const section = await report();
    const oncall = row(section, "On-call ownership");
    expect(
      within(oncall).getByRole("link", { name: "I have done this" }).getAttribute("href"),
    ).toBe("/evidence");
    fireEvent.click(within(oncall).getByRole("button", { name: "Make a project brief" }));
    await waitFor(() => expect(asked).toEqual([{ skill: "On-call ownership" }]));
    expect(await within(oncall).findByText(/Project brief started/)).toBeTruthy();
    // Nothing writes a skill without proof. Learn later / Not for me keep only the person's answer
    // on this device (CO-EVAL-06), never a skill.
    expect(within(section).queryByRole("button", { name: /add skill/i })).toBeNull();
    expect(within(oncall).getByRole("button", { name: "Learn later" })).toBeTruthy();
    expect(within(oncall).getByRole("button", { name: "Not for me" })).toBeTruthy();
  });

  it("f3_a_mentioned_skill_asks_for_numbers_and_a_proven_one_needs_nothing", async () => {
    const section = await report();
    const airflow = row(section, "Airflow");
    expect(within(airflow).getByRole("link", { name: "Add numbers" }).getAttribute("href")).toBe(
      "/evidence",
    );
    expect(within(row(section, "Kafka")).queryByRole("link")).toBeNull();
    expect(within(row(section, "Kafka")).queryByRole("button")).toBeNull();
  });

  it("f3_tailor_resume_for_this_job_goes_to_the_tailor_section", async () => {
    const section = await report();
    expect(
      within(section)
        .getByRole("link", { name: "Tailor resume for this job" })
        .getAttribute("href"),
    ).toBe("#tailor-heading");
  });
});
