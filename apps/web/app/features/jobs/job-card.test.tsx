import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import { JobCard } from "./job-card";
import type { PreviewJob } from "./preview-jobs";

afterEach(cleanup);

const job: PreviewJob = {
  id: "p1",
  title: "Data Engineer",
  company: "Lakeside Talent Partners",
  companyType: "Staffing agency",
  city: "Dallas, TX",
  remote: true,
  postedDaysAgo: 3,
  match: 86,
  skills: ["Python", "Spark"],
  workType: "C2C",
  ratePerHour: 70,
  tone: "mint",
};

it("shows the job facts, the contract type and the rate", () => {
  render(<JobCard job={job} />);
  const card = screen.getByRole("article", { name: "Data Engineer" });
  for (const text of [
    "Dallas, TX",
    "Remote",
    "3 days ago",
    "C2C",
    "Python",
    "$70 /hr",
    "Staffing agency",
  ]) {
    expect(card.textContent).toContain(text);
  }
  expect(screen.getByRole("button", { name: "Apply to Data Engineer" })).toBeTruthy();
});

it("leaves out the rate when it is not known", () => {
  render(<JobCard job={{ ...job, ratePerHour: undefined }} />);
  expect(screen.getByRole("article").textContent).not.toContain("/hr");
});
