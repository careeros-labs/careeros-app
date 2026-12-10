import { describe, expect, it } from "vitest";

import { countsText } from "./data-counts";

describe("countsText", () => {
  it("joins counts the way people say them", () => {
    const n = (count: number, label: string) => ({ key: label, label, count });
    expect(countsText([])).toBe("");
    expect(countsText([n(1, "story")])).toBe("1 story");
    expect(countsText([n(41, "applications"), n(3, "resumes")])).toBe(
      "41 applications and 3 resumes",
    );
    expect(countsText([n(41, "applications"), n(3, "resumes"), n(1, "story")])).toBe(
      "41 applications, 3 resumes and 1 story",
    );
  });
});
