import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import { JobCard, matchLabel } from "./job-card";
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
  pay: { perHour: 70, source: "the posting" },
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
    "$70/hr C2C · from the posting",
    "Staffing agency",
    "86 · Excellent",
  ]) {
    expect(card.textContent).toContain(text);
  }
  expect(screen.getByRole("button", { name: "Apply to Data Engineer" })).toBeTruthy();
});

it("says Pay not stated when the rate is not known", () => {
  render(<JobCard job={{ ...job, pay: undefined }} />);
  expect(screen.getByRole("article").textContent).toContain("Pay not stated");
});

it("names the match: Excellent from 85, Good from 70, Fair from 55, else Low", () => {
  expect([100, 85, 84, 70, 69, 55, 54, 0].map(matchLabel)).toEqual([
    "Excellent",
    "Excellent",
    "Good",
    "Good",
    "Fair",
    "Fair",
    "Low",
    "Low",
  ]);
});
