import { describe, expect, it } from "vitest";
import { MatchPattern } from "wxt/utils/match-patterns";
import { ATS_HOSTS, isAtsUrl } from "./ats-hosts";

// Chrome's matching (as WXT models it), and our own check of frame addresses, must agree.
const matched = (url: string) => {
  const chrome = ATS_HOSTS.some((host) => new MatchPattern(host).includes(url));
  expect(isAtsUrl(url)).toBe(chrome);
  return chrome;
};

describe("ATS_HOSTS", () => {
  it.each([
    "https://boards.greenhouse.io/examplebank/jobs/4242",
    "https://job-boards.greenhouse.io/examplebank/jobs/4242",
    "https://jobs.lever.co/examplebank/1234/apply",
    "https://jobs.ashbyhq.com/examplebank/5678/application",
    "https://apply.workable.com/examplebank/j/ABC123/apply/",
    "https://examplebank.wd5.myworkdayjobs.com/en-US/careers/job/Austin/Data-Engineer_R1",
  ])("runs on the applicant page %s", (url) => {
    expect(matched(url)).toBe(true);
  });

  it.each([
    "https://app.greenhouse.io/people",
    "https://hire.lever.co/candidates",
    "https://app.ashbyhq.com/",
    "https://www.workable.com/",
    "http://boards.greenhouse.io/examplebank/jobs/4242",
    "https://www.linkedin.com/jobs/view/1",
  ])("never runs on recruiter tools, job boards or plain http: %s", (url) => {
    expect(matched(url)).toBe(false);
  });
});
