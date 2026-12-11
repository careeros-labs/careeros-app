import type {
  StatusClock,
  StatusCptOut,
  StatusOut,
  StatusVisaGraceOut,
  UnemploymentOut,
} from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { StatusPage } from "./status-page";

// Fictional dates for the tests only.
const ead: StatusClock = {
  id: "0193b0a0-0000-7000-8000-0000000000e1",
  kind: "ead_end",
  label: "EAD ends",
  ends_on: "2027-06-30",
  days_left: 150,
  act: "You can file to renew now. For most renewals filed on or after 30 Oct 2025 there is no automatic extension (TPS and a STEM OPT extension differ), so file early.",
  source: "Federal Register 2025-19702 (30 Oct 2025) and 2026-20955 (14 Oct 2026)",
  needs_confirm: false,
  confirmed_at: "2026-12-09T12:00:00Z",
  version: 1,
};

type Sent = { method: string; path: string; body: unknown };

const counter: UnemploymentOut = {
  id: "0193b0a0-0000-7000-8000-0000000000e9",
  opt_start: "2027-06-01",
  days_used: 65,
  limit: 90,
  days_left: 25,
  from_sevis: false,
  sevis_days: null,
  sevis_as_of: null,
  warning: "Day 65 of 90 without a job. Talk to your DSO now.",
  note: "Your estimate, counted from the contracts in Money. Your DSO's SEVIS count is official: type it here and it wins.",
  source: "CareerOS book idea/people.md",
  needs_confirm: false,
  confirmed_at: "2026-12-09T12:00:00Z",
  version: 1,
};

const cpt: StatusCptOut = {
  cpt_start: "2026-01-05",
  cpt_end: null,
  months_used: 11,
  limit_months: 12,
  reaches_limit_on: "2027-01-05",
  over_limit: false,
  days_left: 26,
  warning: "30 days or fewer left (a CareerOS reminder, not a legal deadline).",
  eligibility_note: null,
  source: "ICE SEVP, Practical Training",
  source_url: "https://www.ice.gov/sevis/practical-training",
};

const tn: StatusVisaGraceOut = {
  kind: "tn",
  last_work_day: "2026-11-20",
  i94_end: null,
  ends_on: "2027-01-19",
  total_days: 60,
  days_used: 20,
  days_left: 40,
  ended: false,
  warning: null,
  note: "This is an estimate, not legal advice.",
  source: "USCIS, Options for Nonimmigrant Workers Following Termination of Employment",
  source_url: "https://www.uscis.gov/example",
};

function fake(start: StatusClock[], extra: Partial<StatusOut> = {}) {
  let clocks = [...start];
  const sent: Sent[] = [];
  server.use(
    http.get("/api/v1/me/status", () =>
      HttpResponse.json<StatusOut>({
        clocks,
        checked: "2026-12-09",
        rules_may_have_changed: false,
        note: "General information, not legal advice. Your school's DSO or an immigration lawyer decides your case.",
        ...extra,
      }),
    ),
    http.put("/api/v1/me/status/:kind", async ({ request, params }) => {
      const body = (await request.json()) as { ends_on: string; consent: boolean };
      sent.push({ method: "PUT", path: String(params.kind), body });
      const clock = {
        ...ead,
        kind: params.kind as StatusClock["kind"],
        ends_on: body.ends_on,
        needs_confirm: false,
      };
      clocks = [...clocks.filter((c) => c.kind !== clock.kind), clock];
      return HttpResponse.json(clock);
    }),
    http.put("/api/v1/me/status/cpt", async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      sent.push({ method: "PUT", path: "cpt", body });
      return HttpResponse.json(cpt);
    }),
    http.put("/api/v1/me/status/unemployment", async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      sent.push({ method: "PUT", path: "unemployment", body });
      return HttpResponse.json({ ...counter, opt_start: String(body.opt_start) });
    }),
    http.delete("/api/v1/me/status/:kind", ({ params }) => {
      sent.push({ method: "DELETE", path: String(params.kind), body: null });
      clocks = clocks.filter((c) => c.kind !== params.kind);
      return new HttpResponse(null, { status: 204 });
    }),
    http.delete("/api/v1/me/status", () => {
      sent.push({ method: "DELETE", path: "", body: null });
      clocks = [];
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

function open() {
  return renderScreens({ "/me/status": StatusPage }, "/me/status");
}

describe("Work permit dates", () => {
  it("shows each date with days left, what to do now, its source and the not-legal-advice note", async () => {
    fake([ead]);
    open();

    const card = await screen.findByRole("article", { name: "EAD ends" });
    expect(card.textContent).toContain("30 Jun 2027");
    expect(card.textContent).toContain("150 days left");
    expect(card.textContent).toContain("You can file to renew now.");
    expect(card.textContent).toContain("Source: Federal Register 2025-19702");
    expect(screen.getByText(/not legal advice/)).toBeTruthy();
    expect(screen.getByText("Rules checked 9 Dec 2026.")).toBeTruthy();
    expect(screen.queryByText(/rules may have changed/i)).toBeNull();
  });

  it("shows a rule that is not in force as a dated info card, never as a number", async () => {
    fake([], {
      rule_notices: [
        {
          id: "h1b_grace_end_proposed",
          state: "proposed",
          published: "2026-09-11",
          note: "DHS proposed ending this grace period; it is a proposal and not in force.",
          source: "Federal Register 2026-18631",
          source_url: "https://www.federalregister.gov/d/2026-18631",
          checked_on: null,
        },
      ],
    });
    open();

    const card = await screen.findByRole("article", { name: "Proposed rule, 11 Sept 2026" });
    expect(card.textContent).toContain("not in force");
    const link = within(card).getByRole("link", { name: "Federal Register 2026-18631" });
    expect(link.getAttribute("href")).toBe("https://www.federalregister.gov/d/2026-18631");
    expect(card.textContent).toContain("not checked by a person yet");
  });

  it("shows the warning on a clock and offers deadline mode when a clock is shorter than a search", async () => {
    fake(
      [
        {
          ...ead,
          days_left: 25,
          warning: "30 days or fewer left (a CareerOS reminder, not a legal deadline).",
        },
      ],
      {
        deadline_offer: {
          label: "EAD ends",
          days_left: 25,
          typical_days: 102,
          as_of: "Q3 2026",
          source: "Huntr job search trends, Q3 2026",
          source_url: "https://huntr.co/research/job-search-trends-q3-2026",
        },
      },
    );
    open();

    const card = await screen.findByRole("article", { name: "EAD ends" });
    expect(card.textContent).toContain(
      "30 days or fewer left (a CareerOS reminder, not a legal deadline).",
    );
    const offer = screen.getByRole("region", { name: "Shorter than a typical search" });
    expect(offer.textContent).toContain("EAD ends in 25 days");
    expect(offer.textContent).toContain("a typical search takes about 102 days");
    expect(offer.textContent).toContain("Q3 2026");
  });

  it("shows no deadline offer when no clock is short", async () => {
    fake([ead]);
    open();
    await screen.findByRole("article", { name: "EAD ends" });
    expect(screen.queryByRole("region", { name: "Shorter than a typical search" })).toBeNull();
  });

  it("reminds a STEM OPT worker to tell the DSO about a new job within 10 days", async () => {
    fake([], {
      reporting: [
        {
          start_date: "2026-12-07",
          due_on: "2026-12-17",
          days_left: 7,
          label: "Tell your DSO about this job",
          act: "Submit a new Form I-983 to your DSO within 10 days of starting this job.",
          source: "StudyInTheStates, STEM OPT reporting requirements",
          source_url: "https://studyinthestates.dhs.gov/students-stem-opt-reporting-requirements",
        },
      ],
    });
    open();

    const card = await screen.findByRole("article", { name: "Tell your DSO about this job" });
    expect(card.textContent).toContain("Job started 7 Dec 2026");
    expect(card.textContent).toContain("7 days left (by 17 Dec 2026)");
    expect(card.textContent).toContain("Submit a new Form I-983 to your DSO");
  });

  it("says plainly when the 10 days have passed", async () => {
    fake([], {
      reporting: [
        {
          start_date: "2026-11-20",
          due_on: "2026-11-30",
          days_left: -4,
          label: "Tell your DSO about this job",
          act: "Ask your DSO.",
          source: "STEM OPT reporting duties",
          source_url: "https://studyinthestates.dhs.gov/students-stem-opt-reporting-requirements",
        },
      ],
    });
    open();
    const card = await screen.findByRole("article", { name: "Tell your DSO about this job" });
    expect(card.textContent).toContain("The 10 days ended 30 Nov 2026. Tell your DSO now");
  });

  it("shows the H-1B grace period in calm words with the estimate note", async () => {
    fake([], {
      h1b_grace: {
        last_work_day: "2026-12-01",
        i94_end: null,
        ends_on: "2026-12-31",
        total_days: 60,
        days_used: 45,
        days_left: 15,
        ended: false,
        note: "This is an estimate, not legal advice. Ask an immigration lawyer about your own case.",
        source: "8 CFR 214.1(l)(2)",
      },
    });
    open();

    const card = await screen.findByRole("article", { name: "H-1B grace period" });
    expect(card.textContent).toContain("15 of 60 days left · ends 31 Dec 2026");
    expect(card.textContent).toContain("Ask an immigration lawyer");
    expect(card.querySelector(".text-danger")).toBeNull();
  });

  it("says it calmly when the I-94 date came first, and on the last day", async () => {
    const base = {
      last_work_day: "2026-12-01",
      i94_end: "2026-12-20",
      ends_on: "2026-12-20",
      total_days: 19,
      days_used: 19,
      days_left: 0,
      ended: true,
      note: "n",
      source: "s",
    };
    fake([], { h1b_grace: base });
    const view = open();
    const card = await screen.findByRole("article", { name: "H-1B grace period" });
    expect(card.textContent).toContain(
      "Your grace period ended 20 Dec 2026 (your I-94 date came first)",
    );
    expect(card.textContent).not.toContain("The 60 days ended");
    view.unmount();

    fake([], { h1b_grace: { ...base, ended: false, i94_end: null, total_days: 60 } });
    open();
    expect(
      (await screen.findByRole("article", { name: "H-1B grace period" })).textContent,
    ).toContain("Last day today");
  });

  it("stores a date only after the box is ticked", async () => {
    const sent = fake([]);
    open();
    const form = await screen.findByRole("form", { name: "Add a date" });
    fireEvent.change(within(form).getByLabelText("Which date"), { target: { value: "opt_end" } });
    fireEvent.change(within(form).getByLabelText("End date"), { target: { value: "2027-08-01" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save date" }));

    expect(await within(form).findByText("Tick the box to store this date.")).toBeTruthy();
    expect(sent).toEqual([]);

    fireEvent.click(within(form).getByRole("checkbox"));
    fireEvent.click(within(form).getByRole("button", { name: "Save date" }));

    await waitFor(() =>
      expect(sent).toEqual([
        { method: "PUT", path: "opt_end", body: { ends_on: "2027-08-01", consent: true } },
      ]),
    );
  });

  it("asks to confirm a date not confirmed for 90 days, and saving it again confirms", async () => {
    const sent = fake([{ ...ead, needs_confirm: true }]);
    open();
    const card = await screen.findByRole("article", { name: "EAD ends" });
    expect(card.textContent).toContain("Is this date still right?");

    fireEvent.click(within(card).getByRole("button", { name: "Yes, still right" }));

    await waitFor(() =>
      expect(sent).toEqual([
        { method: "PUT", path: "ead_end", body: { ends_on: "2027-06-30", consent: true } },
      ]),
    );
  });

  it("deletes everything only after a second click", async () => {
    const sent = fake([ead]);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Delete all my dates" }));
    expect(sent).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Yes, delete all" }));

    await waitFor(() => expect(sent).toEqual([{ method: "DELETE", path: "", body: null }]));
    expect(await screen.findByText(/No dates stored/)).toBeTruthy();
  });

  it("asks again about the work status when a rule that touches it changed, and one tap confirms", async () => {
    const confirmed: string[] = [];
    fake([], { work_status_needs_confirm: true, work_status_rule_changed_on: "2026-09-11" });
    server.use(
      http.post("/api/v1/me/legal/confirm", () => {
        confirmed.push("confirm");
        return HttpResponse.json({ items: [] });
      }),
    );
    open();

    const card = await screen.findByRole("region", { name: "Is your work status still true?" });
    expect(card.textContent).toContain(
      "A rule that touches your work status changed on 11 Sept 2026",
    );
    fireEvent.click(within(card).getByRole("button", { name: "Still true" }));
    await waitFor(() => expect(confirmed).toEqual(["confirm"]));
  });

  it("shows no work status question when nothing changed", async () => {
    fake([]);
    open();
    await screen.findByText(/No dates stored/);
    expect(screen.queryByRole("region", { name: "Is your work status still true?" })).toBeNull();
  });

  it("says when the rules may have changed", async () => {
    fake([ead], { rules_may_have_changed: true });
    open();
    expect(await screen.findByText(/rules may have changed/i)).toBeTruthy();
  });

  it("shows the OPT days-without-work count with its warning and says it is an estimate", async () => {
    fake([], { unemployment: counter });
    open();

    const card = await screen.findByRole("article", { name: "Days without a job on OPT" });
    expect(card.textContent).toContain("Day 65 of 90");
    expect(card.textContent).toContain("25 days left");
    expect(card.textContent).toContain("Talk to your DSO now.");
    expect(card.textContent).toContain("Your estimate");
  });

  it("stores the OPT start and the DSO count only with the box ticked", async () => {
    const sent = fake([]);
    open();
    const form = await screen.findByRole("form", { name: "OPT counter" });
    fireEvent.change(within(form).getByLabelText("OPT start date"), {
      target: { value: "2027-06-01" },
    });
    fireEvent.change(within(form).getByLabelText("Days your DSO counted (optional)"), {
      target: { value: "30" },
    });
    fireEvent.change(within(form).getByLabelText("Counted as of"), {
      target: { value: "2027-06-30" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save counter" }));
    expect(await within(form).findByText("Tick the box to store these dates.")).toBeTruthy();
    expect(sent).toEqual([]);

    fireEvent.click(within(form).getByRole("checkbox"));
    fireEvent.click(within(form).getByRole("button", { name: "Save counter" }));

    await waitFor(() =>
      expect(sent).toEqual([
        {
          method: "PUT",
          path: "unemployment",
          body: {
            opt_start: "2027-06-01",
            sevis_days: 30,
            sevis_as_of: "2027-06-30",
            consent: true,
          },
        },
      ]),
    );
  });

  it("shows the CPT months with its reminder, the 12-month note and the source", async () => {
    fake([], {
      cpt: {
        ...cpt,
        months_used: 12,
        over_limit: true,
        days_left: null,
        warning: null,
        eligibility_note: "12 months or more of full-time CPT makes you ineligible for OPT.",
      },
    });
    open();
    const card = await screen.findByRole("article", { name: "Full-time CPT months" });
    expect(card.textContent).toContain("12 of 12 months");
    expect(card.textContent).toContain("ineligible for OPT");
    expect(within(card).getByRole("link").getAttribute("href")).toBe(
      "https://www.ice.gov/sevis/practical-training",
    );
  });

  it("shows the CareerOS reminder while CPT is still running", async () => {
    fake([], { cpt });
    open();
    const card = await screen.findByRole("article", { name: "Full-time CPT months" });
    expect(card.textContent).toContain("11 of 12 months");
    expect(card.textContent).toContain("26 days until 12 months");
    expect(card.textContent).toContain("a CareerOS reminder, not a legal deadline");
  });

  it("stores the CPT dates only with the box ticked, and an empty end means still going", async () => {
    const sent = fake([]);
    open();
    const form = await screen.findByRole("form", { name: "CPT dates" });
    const start = within(form).getByLabelText("Full-time CPT start date");
    expect(start.className).toContain("min-h-11");
    fireEvent.change(start, { target: { value: "2026-01-05" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save CPT dates" }));
    expect(await within(form).findByText("Tick the box to store these dates.")).toBeTruthy();
    expect(sent).toEqual([]);

    fireEvent.click(within(form).getByRole("checkbox"));
    fireEvent.click(within(form).getByRole("button", { name: "Save CPT dates" }));
    await waitFor(() =>
      expect(sent).toEqual([
        { method: "PUT", path: "cpt", body: { cpt_start: "2026-01-05", consent: true } },
      ]),
    );
  });

  it("refuses a CPT end before the start", async () => {
    const sent = fake([]);
    open();
    const form = await screen.findByRole("form", { name: "CPT dates" });
    fireEvent.change(within(form).getByLabelText("Full-time CPT start date"), {
      target: { value: "2026-03-01" },
    });
    fireEvent.change(within(form).getByLabelText(/Full-time CPT end date/), {
      target: { value: "2026-02-01" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save CPT dates" }));
    expect(await within(form).findByText("The end date is before the start date.")).toBeTruthy();
    expect(sent).toEqual([]);
  });

  it("shows the TN grace period with calm words and its source", async () => {
    fake([], { visa_grace: tn });
    open();
    const card = await screen.findByRole("article", { name: "TN grace period" });
    expect(card.textContent).toContain("40 of 60 days left");
    expect(card.textContent).toContain("not legal advice");
  });
});
