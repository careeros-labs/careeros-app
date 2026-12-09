import type { CaseStudyOut } from "@careeros/api-client";
import { describe, expect, it } from "vitest";

import { explanations, words } from "./explanations";

// Fictional case study for the tests only.
const study: CaseStudyOut = {
  id: "0193b0a0-0000-7000-8000-0000000000c1",
  title: "Faster nightly loads",
  problem: "Nightly loads took 6 hours. Reports were late every morning.",
  approach: "I measured each step first.",
  built: "I rewrote the joins in Spark. I partitioned the data by day.",
  result: "Loads finish in 40 minutes. Reports are ready by 7 am.",
  learned: "Partition first, then tune joins.",
  skills: ["Spark"],
  url: null,
  evidence_ids: [],
  sources_missing: 0,
  version: 1,
  created_at: "2026-12-09T12:00:00Z",
  updated_at: "2026-12-09T12:00:00Z",
};

const ALL = [study.problem, study.approach, study.built, study.result, study.learned].join(" ");

describe("explanations", () => {
  it("uses only the person's own sentences, whole, in story order", () => {
    const { short } = explanations(study);
    expect(short).toBe(
      "Nightly loads took 6 hours. I rewrote the joins in Spark. Loads finish in 40 minutes.",
    );
    for (const version of Object.values(explanations(study))) {
      for (const sentence of version.split(/(?<=[.!?])\s+/)) expect(ALL).toContain(sentence);
    }
  });

  it("grows from 30 seconds to 2 minutes, each longer one holding the shorter", () => {
    const { short, medium, long } = explanations(study);
    expect(words(short)).toBeLessThanOrEqual(75);
    expect(words(medium)).toBeLessThanOrEqual(150);
    expect(words(long)).toBeLessThanOrEqual(300);
    for (const sentence of short.split(/(?<=[.!?])\s+/)) expect(medium).toContain(sentence);
    for (const sentence of medium.split(/(?<=[.!?])\s+/)) expect(long).toContain(sentence);
    expect(long).toContain("Partition first, then tune joins.");
  });

  it("never cuts a sentence to fit, and works with only some parts", () => {
    const longSentence = `${"word ".repeat(90).trim()}.`;
    const sparse = { ...study, problem: longSentence, approach: null, learned: null };
    const { short } = explanations(sparse);
    expect(short).not.toContain("word word word word word word word word word word word word");
    expect(short).toBe("I rewrote the joins in Spark. Loads finish in 40 minutes.");
  });

  it("treats each line as a sentence, so bullets without full stops stay apart", () => {
    const bullets = {
      ...study,
      built: [
        "Built nightly pipelines in Spark for forty teams across three regions",
        "Moved the reporting jobs to Airflow with retries and alerts",
        "Partitioned the data by day to cut the scan size",
        "Added data quality checks before each load",
        "Wrote the runbook for the on-call engineers",
      ].join("\n"),
    };
    const { short } = explanations(bullets);
    expect(short).toContain(
      "Built nightly pipelines in Spark for forty teams across three regions",
    );
    expect(short).not.toContain("Moved the reporting jobs");
  });

  it("does not split after an abbreviation followed by a lower-case word", () => {
    const abbrev = { ...study, built: "Worked at Example Corp. on data. Then I tuned it." };
    const { long } = explanations(abbrev);
    expect(long).toContain("Worked at Example Corp. on data. Then I tuned it.");
    const { short } = explanations(abbrev);
    expect(short).toContain("Worked at Example Corp. on data.");
  });
});
