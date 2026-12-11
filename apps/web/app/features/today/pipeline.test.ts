import { describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { makeInterview, makeToday, makeTodayApplication } from "../../mocks/today";
import { makeMail } from "../../mocks/mail";
import {
  buildBrief,
  buildColumns,
  daysInStage,
  mailCounts,
  metrics,
  pipelineIsEmpty,
} from "./pipeline";

const NOW = Date.parse("2026-12-14T12:00:00Z");
const daysAgo = (n: number) => new Date(NOW - n * 86_400_000).toISOString();
const app = (id: string, stage: Parameters<typeof makeApplication>[0] = {}) =>
  makeApplication({ id, ...stage });

describe("daysInStage", () => {
  it("counts whole days since the stage changed", () => {
    expect(daysInStage(daysAgo(6.5), NOW)).toBe(6);
    expect(daysInStage(daysAgo(0), NOW)).toBe(0);
  });
});

describe("buildColumns", () => {
  it("groups stages into five columns and leaves closed ones out", () => {
    const cols = buildColumns(
      [
        app("a", { stage: "saved", stage_changed_at: daysAgo(1) }),
        app("b", { stage: "submitted_by_vendor", stage_changed_at: daysAgo(1) }),
        app("c", { stage: "rejected", stage_changed_at: daysAgo(1) }),
        app("d", { stage: "negotiating", stage_changed_at: daysAgo(1) }),
      ],
      makeToday(),
      NOW,
    );
    expect(cols.map((c) => [c.label, c.cards.length])).toEqual([
      ["Saved", 1],
      ["Applied", 1],
      ["Screening", 0],
      ["Interview", 0],
      ["Offer", 1],
    ]);
  });

  it("marks a card stale by its column's own rule", () => {
    const [saved, applied] = buildColumns(
      [
        app("a", { stage: "saved", stage_changed_at: daysAgo(5) }),
        app("b", { stage: "applied", stage_changed_at: daysAgo(5) }),
      ],
      makeToday(),
      NOW,
    );
    expect(saved!.cards[0]!.stale).toBe(true);
    expect(applied!.cards[0]!.stale).toBe(false);
  });

  it("is your move when the API lists a follow-up or a saved job, with the API's next step", () => {
    const today = makeToday({
      follow_ups_due: [makeTodayApplication({ id: "b", next_step: "Send a short note." })],
    });
    const [, applied] = buildColumns(
      [
        app("b", { stage: "applied", stage_changed_at: daysAgo(8) }),
        app("c", { stage: "applied", stage_changed_at: daysAgo(1) }),
      ],
      today,
      NOW,
    );
    const [b, c] = applied!.cards;
    expect([b!.who, b!.step, b!.action.label]).toEqual(["you", "Send a short note.", "Follow up"]);
    expect([c!.who, c!.action.label]).toEqual(["them", "Open"]);
  });

  it("is your move on an interview card when a round is coming", () => {
    const today = makeToday({ interviews_soon: [makeInterview({ application_id: "i" })] });
    const cols = buildColumns([app("i", { stage: "interview" })], today, NOW);
    const card = cols[3]!.cards[0]!;
    expect([card.who, card.action.label]).toEqual(["you", "Open prep"]);
  });

  it("is your move on any saved job: apply or drop it", () => {
    const [saved] = buildColumns([app("a", { stage: "saved" })], makeToday(), NOW);
    expect([saved!.cards[0]!.who, saved!.cards[0]!.action.label]).toEqual(["you", "Apply"]);
  });

  it("puts the longest wait first", () => {
    const [saved] = buildColumns(
      [
        app("a", { stage: "saved", stage_changed_at: daysAgo(1) }),
        app("b", { stage: "saved", stage_changed_at: daysAgo(4) }),
      ],
      makeToday(),
      NOW,
    );
    expect(saved!.cards.map((c) => c.id)).toEqual(["b", "a"]);
  });
});

describe("metrics", () => {
  it("counts this week's applications and the answered share, and leaves out empty tiles", () => {
    const tiles = metrics(
      [
        app("a", { stage: "applied", applied_at: daysAgo(2) }),
        app("b", { stage: "interview", applied_at: daysAgo(20) }),
        app("c", { stage: "saved", applied_at: null }),
      ],
      makeToday(),
      NOW,
    );
    expect(tiles.map((t) => [t.label, t.value, t.truth])).toEqual([
      ["Applications this week", "1", "Sure"],
      ["Answered", "1 of 2", "Fairly sure"],
    ]);
    expect(metrics([], makeToday(), NOW)).toEqual([]);
  });
});

describe("buildBrief", () => {
  it("ranks legal, then interviews, then replies, then follow-ups, and shows at most three", () => {
    const today = makeToday({
      legal_reconfirm: { items: ["Are you authorized to work?"] },
      interviews_soon: [makeInterview()],
      follow_ups_due: [makeTodayApplication()],
    });
    const brief = buildBrief(today, [makeMail({ category: "recruiter_outreach" })]);
    expect(brief.map((b) => b.id)).toEqual(["legal", "interview", "replies"]);
    expect(brief[0]!.to).toBe("#legal-reconfirm");
  });

  it("says when the numbers come from only the newest applications", () => {
    const tiles = metrics(
      [app("a", { stage: "applied", applied_at: daysAgo(1) })],
      makeToday(),
      NOW,
      true,
    );
    expect(tiles.every((t) => t.note.includes("latest 1 applications"))).toBe(true);
  });

  it("is empty when nothing is due", () => {
    expect(buildBrief(makeToday(), [])).toEqual([]);
  });

  it("only counts mail that waits for an answer", () => {
    const brief = buildBrief(makeToday(), [
      makeMail({ category: "rejection" }),
      makeMail({ id: "2", category: "info_request" }),
    ]);
    expect(brief.map((b) => b.id)).toEqual(["replies"]);
  });
});

describe("mailCounts", () => {
  it("counts recruiter mail that waits, and how many are not an application yet", () => {
    const mail = [
      makeMail({ id: "1", category: "recruiter_outreach", application: null }),
      makeMail({ id: "2", category: "info_request" }),
      makeMail({ id: "3", category: "rejection", application: null }),
    ];
    expect(mailCounts(mail)).toEqual({ total: 2, needYou: 1 });
    expect(buildBrief(makeToday(), mail)[0]!.title).toBe("2 recruiter messages, 1 needs you");
    expect(mailCounts([])).toEqual({ total: 0, needYou: 0 });
  });
  it("leaves a scam-risk mail out until the person says it is fine", () => {
    const scam = makeMail({
      id: "4",
      category: "recruiter_outreach",
      application: null,
      triage: { verdict: "scam risk", overridden: false, reasons: [] },
    });
    expect(mailCounts([scam])).toEqual({ total: 0, needYou: 0 });
    expect(mailCounts([{ ...scam, triage: { ...scam.triage!, overridden: true } }])).toEqual({
      total: 1,
      needYou: 1,
    });
  });
});

describe("pipelineIsEmpty", () => {
  it("is true only when every column has no cards", () => {
    expect(pipelineIsEmpty(buildColumns([], makeToday(), NOW))).toBe(true);
    const one = buildColumns(
      [app("a", { stage: "applied", applied_at: daysAgo(1) })],
      makeToday(),
      NOW,
    );
    expect(pipelineIsEmpty(one)).toBe(false);
  });
});
