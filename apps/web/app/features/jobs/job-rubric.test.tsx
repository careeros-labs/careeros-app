import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOB_RUBRIC, makeJob } from "../../mocks/jobs";
import { openJobs, server } from "./test-setup";

const job = makeJob();

function showRubric(answer: object, status = 200) {
  server.use(
    http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(job)),
    http.get(`/api/v1/jobs/${job.id}/rubric`, () => HttpResponse.json(answer, { status })),
  );
  openJobs(`/jobs/${job.id}`);
}

describe("Job rubric", () => {
  it("shows each priority with its need, your proof and the posting's words", async () => {
    showRubric(JOB_RUBRIC);

    const rubric = await screen.findByRole("region", { name: "What this job asks for" });
    const rows = within(rubric).getAllByRole("listitem");
    // Gap report order (CO-EVAL-06): check, missing, nice-to-have, proven.
    expect(rows[0]?.textContent).toContain("No visa sponsorship: must-have, check this yourself");
    expect(rows[1]?.textContent).toContain("On-call ownership: listed, no proof yet");
    expect(rows[1]?.textContent).toContain("keep it running");
    expect(rows[2]?.textContent).toContain("Airflow: nice-to-have, mentioned, not proven yet");
    expect(rows[3]?.textContent).toContain("Kafka: must-have, you have proof (2 stories)");
    expect(rows[3]?.textContent).toContain(
      "From the posting: “Strong SQL and Kafka are required.”",
    );
  });

  it("shows what recruiters check for your target role, with your proof", async () => {
    showRubric(JOB_RUBRIC);

    const role = await screen.findByRole("region", {
      name: "What recruiters check: Data Engineer",
    });
    expect(within(role).getByText(/From your target title/).textContent).toContain("Data Engineer");
    const rows = within(role).getAllByRole("listitem");
    expect(rows[0]?.textContent).toContain("SQL (high): no proof yet");
    expect(rows[1]?.textContent).toContain(
      "Streaming with Kafka or Kinesis (medium): you have proof (2 stories)",
    );
    expect(rows[1]?.textContent).toContain("Good proof: A stream you ran");
  });

  it("says when the posting names nothing we know, and leaves out the role part", async () => {
    showRubric({ role: null, priorities: [], note: "Rules only." });

    expect(
      await screen.findByText("We found no skills or limits in this posting's words."),
    ).toBeTruthy();
    expect(screen.queryByRole("region", { name: /What recruiters check/ })).toBeNull();
  });

  it("remembers Learn later or Not for me on a gap row, per skill, and lets you change it", async () => {
    localStorage.clear();
    showRubric(JOB_RUBRIC);

    const rubric = await screen.findByRole("region", { name: "What this job asks for" });
    const row = within(rubric).getByText("On-call ownership").closest("li")!;
    fireEvent.click(within(row).getByRole("button", { name: "Learn later" }));
    expect(row.textContent).toContain("You will learn this later.");
    expect(within(row).queryByRole("button", { name: "Not for me" })).toBeNull();
    expect(JSON.parse(localStorage.getItem("careeros.skill-plans")!)).toEqual({
      "On-call ownership": "learn_later",
    });

    fireEvent.click(within(row).getByRole("button", { name: "Change" }));
    fireEvent.click(within(row).getByRole("button", { name: "Not for me" }));
    expect(row.textContent).toContain("Not for you.");
    // Another skill's row is not touched.
    const airflow = within(rubric).getByText("Airflow").closest("li")!;
    expect(within(airflow).getByRole("button", { name: "Learn later" })).toBeTruthy();
  });

  it("offers a retry when the rubric cannot be loaded", async () => {
    showRubric({ error: { code: "internal", message: "" } }, 500);

    expect((await screen.findByRole("alert")).textContent).toContain(
      "What this job asks for could not be loaded.",
    );
  });
});
