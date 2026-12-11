import { describe, expect, it } from "vitest";
import { ACTION_WORDS, actionWord, candidateOptions } from "./index";

describe("action words (CO-UX-15)", () => {
  it("every word comes with what the person should do", () => {
    for (const level of ["Sure", "Check", "Unknown"] as const) {
      expect(actionWord(level).word).toBe(level);
      expect(actionWord(level).todo.length).toBeGreaterThan(8);
    }
    expect(actionWord("Check").todo).toBe("Look at it before you send");
    expect(actionWord("Unknown").todo).toBe("You must answer this");
  });

  it("never shares a label with the facts words, and never shows a number", () => {
    const facts = ["Fairly sure", "Estimate", "Not stated"];
    const labels = Object.values(ACTION_WORDS).flatMap((w) => [w.word, w.todo]);
    for (const text of labels) {
      expect(facts).not.toContain(text);
      expect(text).not.toMatch(/\d|%/);
    }
  });
});

describe("candidate answers when a match is not sure (CO-UX-15)", () => {
  const pay = [
    "Select",
    "Hourly",
    "Hourly (W2)",
    "Hourly (C2C)",
    "Salary",
    "Hourly (1099)",
    "Other",
  ];
  it("offers up to 3 options that start with the answer", () => {
    expect(candidateOptions(pay, "Hourly")).toEqual([
      "Hourly (W2)",
      "Hourly (C2C)",
      "Hourly (1099)",
    ]);
  });
  it("offers nothing for one or no fit", () => {
    expect(candidateOptions(pay, "Salary")).toEqual([]);
    expect(candidateOptions(pay, "Weekly")).toEqual([]);
  });
});
