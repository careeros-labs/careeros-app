import { describe, expect, it } from "vitest";

import { firstName, thankYouDraft } from "./thank-you";

const job = { title: "Senior Data Engineer", company_name: "Example Bank" };

describe("Thank-you draft", () => {
  it("uses the interviewer's first name, the job, one topic from the debrief and my name", () => {
    const draft = thankYouDraft({
      job,
      withWhom: "Priya Shah, Example Staffing",
      topic: "their move to streaming pipelines",
      myName: "Ravi",
    });
    expect(draft).toBe(
      "Subject: Thank you — Senior Data Engineer\n\n" +
        "Hi Priya,\n\n" +
        "Thank you for speaking with me about the Senior Data Engineer role at Example Bank. " +
        "I appreciated learning about their move to streaming pipelines. " +
        "I'm interested in the opportunity and happy to provide any additional information.\n\n" +
        "Best,\nRavi",
    );
  });

  it("leaves a clear blank for each thing it does not know", () => {
    const draft = thankYouDraft({
      job: { title: "Data Analyst", company_name: null },
      withWhom: null,
      topic: null,
      myName: null,
    });
    expect(draft).toContain("Hi [Name],");
    expect(draft).toContain("the Data Analyst role at [Company].");
    expect(draft).toContain("learning about [something you talked about].");
    expect(draft.endsWith("Best,\n[Your name]")).toBe(true);
  });

  it("reads a first name from the ways people write who they met", () => {
    expect(firstName("Lina")).toBe("Lina");
    expect(firstName("Sam Lee (Example Staffing)")).toBe("Sam");
    expect(firstName("  Meera, Arjun ")).toBe("Meera");
    expect(firstName("(panel)")).toBeNull();
  });
});
