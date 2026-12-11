import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, type JsonBodyType, delay, http } from "msw";
import { describe, expect, it } from "vitest";

import { JOBS, makeJob, OPEN_TO_YOU_RULE } from "../../mocks/jobs";
import { RATE_CONVERSION } from "../../mocks/network";
import { openJobs, server } from "./test-setup";

const job = makeJob({
  end_client: { value: null, quote: null, source: null, confidence: null },
  description: "Line one.\n<script>alert('hi')</script>",
});

function showJob(answer: JsonBodyType, status = 200) {
  server.use(http.get(`/api/v1/jobs/${job.id}`, () => HttpResponse.json(answer, { status })));
}

function fact(name: string) {
  const facts = screen.getByRole("region", { name: "Contract facts" });
  return within(facts).getByText(name).closest("dt")?.nextElementSibling?.textContent;
}

describe("Job detail", () => {
  it("shows each contract fact with its quote, and Not stated when the value is null", async () => {
    showJob(job);
    openJobs(`/jobs/${job.id}`);

    expect(await screen.findByRole("heading", { name: job.title })).toBeTruthy();
    expect(fact("Employment type")).toBe(
      "ContractFrom the posting: “This is a 12 month contract.”",
    );
    expect(fact("Tax terms")).toBe("C2C, W2From the posting: “C2C or W2”");
    expect(fact("Pay")).toBe("$70–$75/hrFrom the posting: “$70-75/hr on C2C”");
    expect(fact("End client")).toBe("Not stated");
  });

  it("explains C2C, W2, End client and the fit score in place", async () => {
    showJob({ ...job, fit: { score: 86, label: "excellent", reasons: [] } });
    openJobs(`/jobs/${job.id}`);
    const facts = await screen.findByRole("region", { name: "Contract facts" });

    for (const [word, meaning] of [
      ["C2C", /bill through your own company/],
      ["W2", /You are an employee/],
      ["End client", /where the work is really done/],
    ] as const) {
      const id = within(facts).getByRole("button", { name: word }).getAttribute("popovertarget");
      expect(document.getElementById(id ?? "")?.textContent).toMatch(meaning);
    }
    const fit = screen.getByRole("button", { name: "86 · Excellent" });
    expect(document.getElementById(fit.getAttribute("popovertarget") ?? "")?.textContent).toMatch(
      /^fit score: A number from 0 to 100/,
    );
  });

  it("shows a description containing <script> as plain text", async () => {
    showJob(job);
    openJobs(`/jobs/${job.id}`);

    expect(await screen.findByText(/<script>alert\('hi'\)<\/script>/)).toBeTruthy();
    expect(document.querySelector("script")).toBeNull();
  });

  it("links Apply to the employer's site in a new tab, and names the source", async () => {
    showJob(job);
    openJobs(`/jobs/${job.id}`);

    const apply = await screen.findByRole("link", { name: "Apply on the employer's site" });
    expect(apply.getAttribute("href")).toBe(job.apply_url);
    expect(apply.getAttribute("target")).toBe("_blank");
    expect(apply.getAttribute("rel")).toBe("noopener noreferrer nofollow");
    expect(screen.getByRole("link", { name: "Greenhouse" }).getAttribute("href")).toBe(
      job.source.url,
    );
    // "Open N days" is the posted line's fact: said once, there.
    expect(screen.getByText(/Posted \d+ days ago/)).toBeTruthy();
    expect(screen.queryByText(/Open \d+ days/)).toBeNull();
  });

  it("shows the job's plain facts in one line, never the quality number or points", async () => {
    // Days open and reposts are the header's facts, so Honesty does not repeat them.
    showJob({
      ...job,
      requisition: {
        id: "0193b0a0-0000-7000-8000-00000000b001",
        copies: 1,
        first_seen_at: "2026-09-23T08:00:00Z",
        repost_count: 3,
      },
      quality: {
        score: 35,
        parts: [
          { code: "days_open", points: -20, reason: "Open 75 days" },
          { code: "reposts", points: -15, reason: "Reposted 3 times" },
          { code: "scam_signs", points: -40, reason: "1 scam sign" },
          { code: "pay", points: -10, reason: "No pay given" },
          { code: "poster", points: 0, reason: "Posted by the employer" },
        ],
      },
    });
    openJobs(`/jobs/${job.id}`);

    const facts = await screen.findByRole("region", { name: "Job honesty" });
    // Warning signs are listed above with the posting's words, so they are not repeated here.
    expect(facts.textContent).toBe("No pay given · Posted by the employer");
    expect(screen.getAllByText(/Reposted 3 times/)).toHaveLength(1);
    expect(screen.queryByText(/35|\/100|-20|points/)).toBeNull();
    expect(screen.queryByText(/Open 75 days/)).toBeNull();
  });

  it("never turns an apply_url that is not http(s) into a link", async () => {
    showJob({ ...job, apply_url: "javascript:alert(1)" });
    openJobs(`/jobs/${job.id}`);

    await screen.findByRole("heading", { name: job.title });
    expect(screen.queryByRole("link", { name: /Apply/ })).toBeNull();
    expect(screen.getByText("No apply link we can open safely.")).toBeTruthy();
  });

  it("says the job was removed when the API answers 404", async () => {
    showJob({ error: { code: "not_found", message: "" } }, 404);
    openJobs(`/jobs/${job.id}?tax_terms=c2c`);

    expect(await screen.findByText("This job was removed.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to jobs" }).getAttribute("href")).toBe(
      "/jobs?tax_terms=c2c",
    );
  });

  it("Save turns into Saved at once and goes back on a server error", async () => {
    showJob(job);
    let answer = 500;
    server.use(
      http.post("/api/v1/applications", async () => {
        await delay(50);
        return HttpResponse.json({ error: { code: "x", message: "" } }, { status: answer });
      }),
    );
    openJobs(`/jobs/${job.id}`);

    fireEvent.click(await screen.findByRole("button", { name: `Save ${job.title}` }));
    expect(await screen.findByText("Saved")).toBeTruthy();
    expect(await screen.findByText("Could not save. Try again.")).toBeTruthy();
    expect(screen.getByRole("button", { name: `Save ${job.title}` })).toBeTruthy();

    answer = 201;
    showJob({
      ...job,
      my_application: { id: "0193b0a0-0000-7000-8000-0000000000f1", stage: "saved" },
    });
    fireEvent.click(screen.getByRole("button", { name: `Save ${job.title}` }));
    expect(await screen.findByRole("link", { name: "Open in Applications" })).toBeTruthy();
  });

  it("shows the stage when the job is already in Applications", async () => {
    showJob({
      ...job,
      my_application: { id: "0193b0a0-0000-7000-8000-0000000000f1", stage: "interview" },
    });
    openJobs(`/jobs/${job.id}`);

    expect(await screen.findByText("Interview")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Save/ })).toBeNull();
  });
});

describe("Why this job", () => {
  it("shows the backend's match label, then each reason with its status in words", async () => {
    showJob({
      ...job,
      fit: {
        score: 86,
        label: "excellent",
        reasons: [
          { fact: "skills", status: "match", text: "Python and Spark are in your skills." },
          { fact: "pay", status: "miss", text: "$70/hr is below your $80/hr floor." },
          { fact: "tax_terms", status: "check", text: "The posting didn't say C2C or W2." },
        ],
      },
    });
    openJobs(`/jobs/${job.id}`);

    const why = await screen.findByRole("region", { name: "Why this job: 86 · Excellent" });
    expect(
      within(why)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      "Matches: Python and Spark are in your skills.",
      "Does not match: $70/hr is below your $80/hr floor.",
      "Check this: The posting didn't say C2C or W2.",
    ]);
  });

  it("says the job is not open to you instead of asking for preferences", async () => {
    showJob({
      ...job,
      fit: { score: 40, label: "low", reasons: [] },
      open_to_you: {
        ...OPEN_TO_YOU_RULE,
        state: "not_open",
        reason: "Limited.",
        quote: "US citizens only",
      },
    });
    openJobs(`/jobs/${job.id}`);

    expect(
      await screen.findByText((_, el) => el?.textContent === "Not open to you: “US citizens only”"),
    ).toBeTruthy();
    expect(screen.queryByText("Set your preferences to see how well jobs fit")).toBeNull();
    expect(document.getElementById("why-this-job")).toBeNull();
  });

  it("shows the rule, its official page, its date and that it is not legal advice", async () => {
    showJob({
      ...job,
      open_to_you: { ...OPEN_TO_YOU_RULE, state: "check", reason: "Ask first.", quote: null },
    });
    openJobs(`/jobs/${job.id}`);

    const link = await screen.findByRole("link", { name: OPEN_TO_YOU_RULE.rule });
    expect(link.getAttribute("href")).toBe(OPEN_TO_YOU_RULE.rule_link);
    expect(link.getAttribute("rel")).toContain("noopener");
    const rule = link.closest("p");
    expect(rule?.textContent).toContain("(rules written Dec 7, 2026)");
    expect(rule?.textContent).toContain(OPEN_TO_YOU_RULE.note);
  });

  it("asks for preferences when there is no fit yet", async () => {
    showJob(job);
    openJobs(`/jobs/${job.id}`);

    const hint = await screen.findByRole("link", {
      name: "Set your preferences to see how well jobs fit",
    });
    expect(hint.getAttribute("href")).toBe("/me");
  });

  it("says plainly when the account has no access to the job", async () => {
    showJob({ error: { code: "csrf_failed", message: "" } }, 403);
    openJobs(`/jobs/${job.id}`);

    expect(await screen.findByText("You don't have access to this.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("says how many times the same opening is posted, only when it is more than once", async () => {
    const requisition = {
      id: "0193b0a0-0000-7000-8000-00000000f0f0",
      copies: 3,
      first_seen_at: "2026-12-01T09:00:00Z",
      repost_count: 0,
    };
    showJob({ ...job, requisition });
    openJobs(`/jobs/${job.id}`);
    expect(await screen.findByText(/3 copies open/)).toBeTruthy();
  });

  it("says nothing about copies for a job posted once", async () => {
    showJob({ ...job, requisition: { id: "x", copies: 1, first_seen_at: "", repost_count: 0 } });
    openJobs(`/jobs/${job.id}`);
    expect(await screen.findByRole("heading", { name: job.title })).toBeTruthy();
    expect(screen.queryByText(/copies open/)).toBeNull();
  });

  it("never says Not reposted: the reposts line shows only when the opening came back", async () => {
    const quality = {
      score: 90,
      parts: [{ code: "reposts", points: 0, reason: "Not reposted" }],
    };
    showJob({
      ...job,
      quality,
      requisition: { id: "x", copies: 1, first_seen_at: "", repost_count: 0 },
    });
    openJobs(`/jobs/${job.id}`);
    expect(await screen.findByRole("heading", { name: job.title })).toBeTruthy();
    expect(screen.queryByText(/eposted/)).toBeNull();
  });
});

describe("Company, warnings and work authorization", () => {
  const staffing = JOBS[1]!;

  function showOther(answer: typeof staffing) {
    server.use(http.get(`/api/v1/jobs/${answer.id}`, () => HttpResponse.json(answer)));
    openJobs(`/jobs/${answer.id}`);
  }

  it("proves the company kind with the posting's words, or says it comes from our list", async () => {
    showOther(staffing);
    const title = await screen.findByRole("heading", { name: staffing.title });
    expect(title.closest("header")?.textContent).toContain(
      "Lakeside Talent Partners · Staffing agencyFrom the posting: “We are an IT staffing firm hiring for our client.”",
    );
  });

  it("says Listed as a staffing firm when there is no quote for the kind", async () => {
    showOther({ ...staffing, company: { ...staffing.company!, kind_quote: null } });
    expect(await screen.findByText("Listed as a staffing firm")).toBeTruthy();
  });

  it("shows each warning's reason and the posting's words, and keeps the job", async () => {
    showOther(staffing);
    const warnings = await screen.findByRole("region", { name: "Before you apply" });
    expect(
      within(warnings)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      "Be careful: Asks for a feeFrom the posting: “A $200 onboarding fee is due before you start.”",
      "Check: Wants to talk only on a chat appFrom the posting: “Message our recruiter on a chat app to apply.”",
    ]);
    expect(document.body.textContent).not.toMatch(/fraud|scam/i);
    expect(screen.getByRole("link", { name: "Apply on the employer's site" })).toBeTruthy();
  });

  it("has no warnings section when the job has no flags", async () => {
    showJob(job);
    openJobs(`/jobs/${job.id}`);
    await screen.findByRole("heading", { name: job.title });
    expect(screen.queryByRole("region", { name: "Before you apply" })).toBeNull();
  });

  it("shows each work authorization fact with its quote or Not stated, and that it is not legal advice", async () => {
    showOther(staffing);
    const panel = await screen.findByRole("region", { name: "Work authorization" });
    const value = (name: string) => within(panel).getByText(name).nextElementSibling?.textContent;
    expect(value("Citizenship")).toBe(
      "US citizens or green card holdersFrom the posting: “US citizens and green card holders only.”",
    );
    expect(value("Sponsorship")).toBe("Not offeredFrom the posting: “No visa sponsorship.”");
    expect(value("Clearance")).toBe("Not stated");
    expect(value("Export control")).toBe("Not stated");
    expect(panel.textContent).toContain(
      "Not legal advice. General information from the posting text, not legal advice.",
    );
  });

  it("warns on a US-citizens-only job that is not a clearance job, and only then", async () => {
    const usc = { value: "usc", quote: "US citizens only.", source: "rules", confidence: 0.9 };
    const cleared = {
      value: "required",
      quote: "Active Secret clearance.",
      source: "rules",
      confidence: 0.9,
    };
    const withFacts = (citizenship: object, clearance: object) => ({
      ...staffing,
      work_authorization: { ...staffing.work_authorization, citizenship, clearance },
    });
    const warning = /asks for no security clearance/;

    server.use(
      http.get(`/api/v1/jobs/${staffing.id}`, () =>
        HttpResponse.json(withFacts(usc, staffing.work_authorization.clearance)),
      ),
    );
    const { unmount } = openJobs(`/jobs/${staffing.id}`);
    const panel = await screen.findByRole("region", { name: "Work authorization" });
    expect(within(panel).getByRole("note").textContent).toBe(
      "US citizens only, and the post asks for no security clearance. US law protects many green card holders, refugees and asylees from being turned away for not being citizens, unless a law, regulation, executive order or government contract requires it. Treat this as a warning sign. Your rights (US Justice Department)",
    );
    expect(within(panel).getByText(warning)).toBeTruthy();
    const rights = within(panel).getByRole("link", { name: /rights/ });
    expect(rights.getAttribute("href")).toBe(
      "https://www.justice.gov/crt/lawful-permanent-residents-employment-rights-under-immigration-and-nationality-act",
    );
    expect(rights.getAttribute("target")).toBe("_blank");
    expect(rights.getAttribute("rel")).toContain("noreferrer");
    expect(document.body.textContent).not.toMatch(/illegal/i);
    unmount();

    server.use(
      http.get(`/api/v1/jobs/${staffing.id}`, () => HttpResponse.json(withFacts(usc, cleared))),
    );
    const second = openJobs(`/jobs/${staffing.id}`);
    await screen.findByRole("region", { name: "Work authorization" });
    expect(screen.queryByText(warning)).toBeNull();
    second.unmount();

    showOther(staffing);
    await screen.findByRole("region", { name: "Work authorization" });
    expect(screen.queryByText(warning)).toBeNull();
  });

  it("shows a value this screen has no words for as it came, never as Not stated", async () => {
    const newer = { quote: "Must hold a Public Trust.", source: "rules", confidence: 0.9 };
    server.use(
      http.get(`/api/v1/jobs/${staffing.id}`, () =>
        HttpResponse.json({
          ...staffing,
          work_authorization: {
            ...staffing.work_authorization,
            clearance: { ...newer, value: "public_trust" },
          },
        }),
      ),
    );
    openJobs(`/jobs/${staffing.id}`);
    const panel = await screen.findByRole("region", { name: "Work authorization" });
    expect(within(panel).getByText("Clearance").nextElementSibling?.textContent).toBe(
      "public_trustFrom the posting: “Must hold a Public Trust.”",
    );
  });

  it("opens Compare pay with the job's pay filled in, and hides it when the pay is unknown", async () => {
    showJob(job);
    server.use(http.post("/api/v1/rates/convert", () => HttpResponse.json(RATE_CONVERSION)));
    const { unmount } = openJobs(`/jobs/${job.id}`);

    fireEvent.click(await screen.findByRole("button", { name: "Compare pay" }));
    const dialog = screen.getByRole("dialog", { name: "Compare pay" });
    expect(within(dialog).getByLabelText<HTMLInputElement>("Amount").value).toBe("70");
    expect(within(dialog).getByLabelText<HTMLSelectElement>("Pay type").value).toBe("c2c");
    unmount();

    showJob({ ...job, pay: null });
    openJobs(`/jobs/${job.id}`);
    expect(await screen.findByRole("heading", { name: job.title })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Compare pay" })).toBeNull();
  });
});
