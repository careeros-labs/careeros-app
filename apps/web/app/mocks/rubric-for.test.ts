import { describe, expect, it } from "vitest";

import { JOBS, rubricFor } from "./jobs";

const authorization = (job: (typeof JOBS)[number]) =>
  rubricFor(job).priorities.filter((p) => p.kind === "work_authorization");

describe("rubricFor", () => {
  it("shows a no-sponsorship priority only when the job's own facts say it, with that quote", () => {
    const [unknown, notOffered] = JOBS;
    expect(unknown?.work_authorization.sponsorship.value).toBeNull();
    expect(authorization(unknown!)).toEqual([]);
    expect(authorization(notOffered!).map((p) => p.quote)).toEqual(["No visa sponsorship."]);
  });
});
