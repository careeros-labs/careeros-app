import type { JobDetail, SkillIn } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { PREFERENCES, PROFILE } from "../../mocks/profile";
import { openJobs, server } from "./test-setup";

const SPARK_QUOTE = "Build data pipelines in Python and Spark.";

function withSkills(overrides: Partial<JobDetail["skills"]> = {}): JobDetail {
  const job = makeJob();
  return makeJob({
    skills: {
      ...job.skills,
      nice_to_have: [{ name: "Kafka", quote: "Kafka is a plus.", have: false }],
      summary: "You match 1 of 2 required skills and 0 of 1 nice-to-have.",
      ...overrides,
    },
  });
}

/** Answers the job (after an add, with Spark marked as yours) and records each skill sent. */
function api({ profile = true, addStatus = 200 } = {}) {
  const sent: SkillIn[] = [];
  let job = withSkills();
  server.use(
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)),
    http.get("/api/v1/profiles", () => HttpResponse.json(profile ? [PROFILE] : [])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    http.post("/api/v1/profiles/default/skills", async ({ request }) => {
      sent.push((await request.json()) as SkillIn);
      if (addStatus !== 200) {
        const code = addStatus === 422 ? "validation_failed" : "x";
        return HttpResponse.json({ error: { code, message: "" } }, { status: addStatus });
      }
      const required = job.skills.required.map((s) => ({ ...s, have: true }));
      job = withSkills({ required, summary: "You match 2 of 2 required skills." });
      return HttpResponse.json({ skills: ["Python", "Spark"] });
    }),
  );
  openJobs(`/jobs/${job.id}`);
  return sent;
}

function skills() {
  return screen.getByRole("region", { name: "Skills" });
}

describe("Skills on a job", () => {
  it("shows required and nice-to-have skills with the posting's words", async () => {
    api();
    await screen.findByText("You match 1 of 2 required skills and 0 of 1 nice-to-have.");
    const required = within(skills()).getByRole("list", { name: "Required" });
    expect(within(required).getAllByRole("listitem")).toHaveLength(2);
    expect(required.textContent).toContain("Python · You have this");
    expect(required.textContent).toContain(`From the posting: “${SPARK_QUOTE}”`);
    const nice = within(skills()).getByRole("list", { name: "Nice to have" });
    expect(nice.textContent).toContain("Kafka");
  });

  it("adds a skill with I have this and shows it as yours", async () => {
    const sent = api();
    fireEvent.click(await screen.findByRole("button", { name: "I have this: Spark" }));
    expect(await screen.findByText("Added Spark to your skills.")).toBeTruthy();
    expect(await screen.findByText("You match 2 of 2 required skills.")).toBeTruthy();
    expect(sent).toEqual([{ skill: "Spark" }]);
    expect(within(skills()).queryByRole("button", { name: "I have this: Spark" })).toBeNull();
  });

  it("asks for a profile first when there is none", async () => {
    api({ profile: false });
    await screen.findByText("You match 1 of 2 required skills and 0 of 1 nice-to-have.");
    expect(
      within(skills()).getByRole("link", { name: "Add your skills in your profile" }),
    ).toBeTruthy();
    expect(within(skills()).queryByRole("button", { name: /I have this/ })).toBeNull();
  });

  it("says when adding fails", async () => {
    api({ addStatus: 500 });
    fireEvent.click(await screen.findByRole("button", { name: "I have this: Spark" }));
    expect(await screen.findByText("Could not add. Try again.")).toBeTruthy();
  });

  it("says when the profile already has 100 skills", async () => {
    api({ addStatus: 422 });
    fireEvent.click(await screen.findByRole("button", { name: "I have this: Kafka" }));
    expect(await screen.findByText("Your profile has 100 skills. Remove one first.")).toBeTruthy();
  });

  it("says plainly when the posting names no known skills", async () => {
    const job = makeJob({
      skills: {
        required: [],
        nice_to_have: [],
        summary: "This posting names no skills we know yet.",
      },
    });
    server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
    openJobs(`/jobs/${job.id}`);
    expect(await screen.findByText("This posting names no skills we know yet.")).toBeTruthy();
    expect(within(skills()).queryByRole("list")).toBeNull();
  });
});

describe("Friction warnings on a job", () => {
  it("shows a long unpaid task as a check with the posting's words, and keeps the job", async () => {
    const quote = "Next, a take-home assignment that takes 4-6 hours to finish.";
    const job = makeJob({
      quality_flags: [
        {
          code: "long_unpaid_task",
          level: "check",
          reason: "Asks for a take-home task of 3 hours or more and does not say it is paid.",
          quote,
        },
      ],
    });
    server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)));
    openJobs(`/jobs/${job.id}`);
    const warnings = await screen.findByRole("region", { name: "Before you apply" });
    expect(warnings.textContent).toContain("Check: Asks for a take-home task of 3 hours or more");
    expect(warnings.textContent).toContain(`From the posting: “${quote}”`);
    expect(screen.getByRole("heading", { name: job.title })).toBeTruthy();
  });
});
