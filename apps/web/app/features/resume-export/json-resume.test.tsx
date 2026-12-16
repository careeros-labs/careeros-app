import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CONTACT, PREFERENCES } from "../../mocks/profile";
import { JsonResumeLink, toJsonResume } from "./json-resume";

describe("JSON Resume", () => {
  it("holds only the person's own facts, never the work status or pay floors", () => {
    const resume = toJsonResume("ravi@example.com", CONTACT, {
      ...PREFERENCES,
      work_status: "green_card",
      work_status_consent: true,
    });
    expect(resume).toEqual({
      basics: {
        name: "Ravi Kumar",
        label: "Data Engineer",
        email: "ravi@example.com",
        location: { city: "Austin", region: "TX" },
        profiles: [{ network: "LinkedIn", url: "https://www.linkedin.com/in/ravi-example" }],
      },
      work: [{ name: "Example Bank", position: "Data Engineer" }],
      skills: [{ name: "Python" }, { name: "Spark" }],
    });
    expect(JSON.stringify(resume)).not.toContain("green_card");
    expect(JSON.stringify(resume)).not.toContain("65");
  });

  it("leaves out what the person did not fill in", () => {
    const resume = toJsonResume("ravi@example.com", undefined, undefined);
    expect(resume).toEqual({ basics: { email: "ravi@example.com" } });
  });

  it("offers the file as a download, made in the browser", () => {
    render(<JsonResumeLink email="ravi@example.com" contact={CONTACT} preferences={PREFERENCES} />);
    const link = screen.getByRole("link", { name: "Download as JSON Resume" });
    expect(link.getAttribute("download")).toBe("resume.json");
    const href = link.getAttribute("href") ?? "";
    expect(href.startsWith("data:application/json;charset=utf-8,")).toBe(true);
    const json = JSON.parse(decodeURIComponent(href.split(",").slice(1).join(",")));
    expect(json.basics.name).toBe("Ravi Kumar");
  });

  it("carries confirmed contractor details, proven evidence and plain answers in x-careeros", () => {
    const at = "2026-12-09T12:00:00Z";
    const answer = { kind: "text" as const, question_text_example: null, source: "user" as const };
    const stamp = { version: 1, created_at: at, updated_at: at };
    const resume = toJsonResume("ravi@example.com", undefined, undefined, [], {
      answers: [
        { key: "notice_period", answer: "Two weeks", legal: false, ...answer, ...stamp },
        { key: "authorized_to_work", answer: true, legal: true, ...answer, ...stamp },
        { key: "desired_rate", answer: "$70/h C2C", legal: false, ...answer, ...stamp },
        { key: "q_payrange", answer: "$140k-$160k", legal: false, ...answer, ...stamp },
      ],
      engagements: [
        {
          line: 12,
          employer_of_record: null,
          client: null,
          vendor: null,
          implementation_partner: null,
          tax_type: null,
          environment_tools: [],
          confirmed: {
            client: "Example Bank",
            employer_of_record: "Example Staffing",
            tax_type: "c2c",
            environment_tools: ["Spark"],
            confirmed_at: at,
            version: 1,
          },
        },
        {
          line: 30,
          employer_of_record: { value: "Draft Corp", line: 30 },
          client: null,
          vendor: null,
          implementation_partner: null,
          tax_type: null,
          environment_tools: [],
          confirmed: null,
        },
      ],
      evidence: [
        {
          id: "0193b0a0-0000-7000-8000-0000000000e1",
          origin: "typed",
          verified: true,
          where: "Example Bank",
          skills: ["Spark"],
          source_line: null,
          ...stamp,
        },
        {
          id: "0193b0a0-0000-7000-8000-0000000000e2",
          origin: "resume",
          verified: false,
          where: "Draft Corp",
          source_line: 30,
          ...stamp,
        },
      ],
    });
    expect(resume["x-careeros"]).toEqual({
      version: 1,
      answers: [{ key: "notice_period", answer: "Two weeks" }],
      engagements: [
        {
          line: 12,
          client: "Example Bank",
          employer_of_record: "Example Staffing",
          tax_type: "c2c",
          environment_tools: ["Spark"],
        },
      ],
      evidence: [
        { id: "0193b0a0-0000-7000-8000-0000000000e1", where: "Example Bank", skills: ["Spark"] },
      ],
    });
    const text = JSON.stringify(resume);
    for (const never of ["authorized_to_work", "$70/h", "Draft Corp"])
      expect(text).not.toContain(never);
  });

  it("lists case studies as projects", () => {
    const resume = toJsonResume("ravi@example.com", undefined, undefined, [
      {
        id: "0193b0a0-0000-7000-8000-0000000000c1",
        title: "Faster nightly loads",
        problem: "Nightly loads took 6 hours.",
        approach: null,
        built: "Rewrote the joins in Spark.",
        result: "Loads finish in 40 minutes.",
        learned: null,
        skills: ["Spark"],
        url: "https://example.com/loads",
        evidence_ids: [],
        version: 1,
        created_at: "2026-12-09T12:00:00Z",
        updated_at: "2026-12-09T12:00:00Z",
      },
    ]);
    expect(resume.projects).toEqual([
      {
        name: "Faster nightly loads",
        description: "Nightly loads took 6 hours.",
        highlights: ["Rewrote the joins in Spark.", "Loads finish in 40 minutes."],
        keywords: ["Spark"],
        url: "https://example.com/loads",
      },
    ]);
  });
});
