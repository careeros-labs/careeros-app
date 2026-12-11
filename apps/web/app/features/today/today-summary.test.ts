import type { TodayOut } from "@careeros/api-client";
import { describe, expect, it } from "vitest";

import { makeJob } from "../../mocks/jobs";
import { makeInterview, makeToday, makeTodayApplication } from "../../mocks/today";
import { summarise } from "./today-summary";

const NOW = Date.parse("2026-12-10T12:00:00Z");
const texts = (t: TodayOut, setupDue = false) =>
  summarise(t, { now: NOW, setupDue }).facts.map((f) => f.text);
/** Counts follow the lists, except where a test says the API counted more than it listed. */
const withCounts = (t: TodayOut, c: Partial<TodayOut["counts"]>): TodayOut => ({
  ...t,
  counts: { ...t.counts, ...c },
});
const round = (iso: string, company = "Acme") =>
  makeInterview({ starts_at: iso, job: { ...makeInterview().job, company_name: company } });

describe("summarise", () => {
  it("says nothing only when every list is empty", () => {
    expect(summarise(makeToday(), { now: NOW })).toEqual({ facts: [], next: null });
  });

  it("uses only real counts and leaves out zeros", () => {
    const today = makeToday({
      follow_ups_due: [makeTodayApplication({ company_name: "Apex" })],
      interviews_soon: [round("2026-12-17T15:00:00Z"), round("2026-12-18T15:00:00Z")],
    });
    const s = summarise(today, { now: NOW });
    expect(s.facts).toEqual([
      { text: "2 interviews in the next 7 days", own: true },
      { text: "1 follow-up due", own: true },
    ]);
    expect(s.next).toBe("Start with Apex: send the follow-up.");
  });

  it("is not empty for a legal answer to confirm, and puts it first", () => {
    const today = {
      ...makeToday({ interviews_soon: [round("2026-12-17T15:00:00Z")] }),
      legal_reconfirm: { items: ["a", "b"] },
    };
    const s = summarise(today, { now: NOW });
    expect(s.facts[0]).toEqual({ text: "2 answers to confirm are still true", own: true });
    expect(s.next).toBe("Start by confirming your answers are still true.");
  });

  it("counts rounds to write questions down for", () => {
    expect(texts(makeToday({ debriefs_due: [makeInterview(), makeInterview()] }))).toEqual([
      "2 interviews to write the questions down for",
    ]);
  });

  it("counts questions to go over again", () => {
    const q = { round_id: "r", question: "q", step: 0, job: makeInterview().job } as never;
    expect(texts(makeToday({ reviews_due: [q] }))).toEqual(["1 question to go over again"]);
  });

  it("counts saved jobs waiting", () => {
    expect(
      texts(makeToday({ saved_not_applied: [makeTodayApplication(), makeTodayApplication()] })),
    ).toEqual(["2 saved jobs not applied to"]);
  });

  it("counts applications with no reply for a while", () => {
    expect(texts(withCounts(makeToday(), { maybe_ghosted: 3 }))).toEqual([
      "3 applications with no reply for a while",
    ]);
  });

  it("is not empty while setup is unfinished", () => {
    expect(texts(makeToday(), true)).toEqual(["your setup is not finished"]);
  });

  it("shows at most 3 facts, most urgent first, and marks new jobs as not own data", () => {
    const today = withCounts(
      makeToday({
        interviews_soon: [round("2026-12-17T15:00:00Z")],
        follow_ups_due: [makeTodayApplication()],
        saved_not_applied: [makeTodayApplication()],
      }),
      { new_matches: 4 },
    );
    expect(summarise(today, { now: NOW }).facts.map((f) => f.text)).toEqual([
      "1 interview in the next 7 days",
      "1 follow-up due",
      "1 saved job not applied to",
    ]);
    expect(summarise(makeToday({ new_matches: [] }), { now: NOW }).facts).toEqual([]);
    expect(
      summarise(makeToday({ new_matches: [makeJob(), makeJob(), makeJob(), makeJob()] }), {
        now: NOW,
      }).facts,
    ).toEqual([{ text: "4 new jobs that fit you", own: false }]);
  });

  it("says when the count is more than what is listed below", () => {
    const today = withCounts(makeToday({ follow_ups_due: [makeTodayApplication()] }), {
      follow_ups_due: 12,
      new_matches: 12,
    });
    expect(texts(today)).toEqual([
      "12 follow-ups due (first 1 below)",
      "12 new jobs that fit you (best 0 below)",
    ]);
  });

  it("puts an interview within 2 days before a follow-up as the next step", () => {
    const today = makeToday({
      follow_ups_due: [makeTodayApplication({ company_name: "Apex" })],
      interviews_soon: [round("2026-12-11T15:00:00Z", "Beta")],
    });
    expect(summarise(today, { now: NOW }).next).toBe("Get ready for Beta's interview.");
  });

  it("keeps the follow-up first when the interview is 3 days away", () => {
    const today = makeToday({
      follow_ups_due: [makeTodayApplication({ company_name: "Apex" })],
      interviews_soon: [round("2026-12-13T15:00:00Z", "Beta")],
    });
    expect(summarise(today, { now: NOW }).next).toBe("Start with Apex: send the follow-up.");
  });

  it("says a note to send after an interview, by name when there is one", () => {
    const job = { ...makeInterview().job, company_name: "Acme" };
    const nudge = (kind: "thank_you" | "follow_up") => ({
      round_id: crypto.randomUUID(),
      kind,
      due_on: "2026-12-10",
      job,
    });
    expect(texts(makeToday({ round_nudges: [nudge("thank_you")] }))).toEqual([
      "Thank-you note to Acme is ready to send",
    ]);
    expect(texts(makeToday({ round_nudges: [nudge("follow_up")] }))).toEqual([
      "Follow-up note to Acme is ready to send",
    ]);
    expect(texts(makeToday({ round_nudges: [nudge("thank_you"), nudge("follow_up")] }))).toEqual([
      "2 notes to send after interviews",
    ]);
  });
});
