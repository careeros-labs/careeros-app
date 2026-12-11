import type {
  ApplicationOut,
  ApplicationOutStage,
  MailMessageOut,
  TodayOut,
} from "@careeros/api-client";

import { isFlagged } from "../inbox/triage-line";

const DAY = 86_400_000;

export type Move = "you" | "them";
export type Truth = "Sure" | "Fairly sure";

type ColumnRule = {
  id: string;
  label: string;
  stages: ApplicationOutStage[];
  /** Days in the stage after which a card is marked stale. */
  staleDays: number;
  hue: "saved" | "applied" | "screen" | "interview" | "offer";
};

// Closed stages (accepted, not selected, withdrawn, no reply) are not on the board.
// shortcut: stale limits are fixed guesses (a saved job cools fastest); make them a setting when asked.
export const COLUMN_RULES: ColumnRule[] = [
  { id: "saved", label: "Saved", stages: ["saved"], staleDays: 5, hue: "saved" },
  {
    id: "applied",
    label: "Applied",
    stages: ["applied", "submitted_by_vendor"],
    staleDays: 7,
    hue: "applied",
  },
  {
    id: "screening",
    label: "Screening",
    stages: ["screening", "assessment"],
    staleDays: 7,
    hue: "screen",
  },
  { id: "interview", label: "Interview", stages: ["interview"], staleDays: 7, hue: "interview" },
  { id: "offer", label: "Offer", stages: ["offer", "negotiating"], staleDays: 3, hue: "offer" },
];

export type Card = {
  id: string;
  jobId: string;
  title: string;
  company: string | null;
  days: number;
  stale: boolean;
  who: Move;
  step: string;
  action: { label: string; to: string };
};

export type Column = { id: string; label: string; hue: ColumnRule["hue"]; cards: Card[] };

export function daysInStage(changedAt: string, now: number): number {
  return Math.max(0, Math.floor((now - Date.parse(changedAt)) / DAY));
}

function cardFor(a: ApplicationOut, rule: ColumnRule, today: TodayOut, now: number): Card {
  const days = daysInStage(a.stage_changed_at, now);
  const waiting = [...today.follow_ups_due, ...today.saved_not_applied].find((t) => t.id === a.id);
  const round = today.interviews_soon.some((r) => r.application_id === a.id);
  const job = `/jobs/${a.job.id}`;
  let who: Move = "them";
  let step = "No move needed yet.";
  let action = { label: "Open", to: job };
  if (waiting) {
    who = "you";
    step = waiting.next_step;
    action = { label: a.stage === "saved" ? "Apply" : "Follow up", to: job };
  } else if (round) {
    who = "you";
    step = "An interview is coming up. Get ready.";
    action = { label: "Open prep", to: "/applications?tab=interviews" };
  } else if (rule.id === "saved") {
    who = "you";
    step = "Review the job and apply, or drop it.";
    action = { label: "Apply", to: job };
  } else if (rule.id === "offer") {
    who = "you";
    step = "Read the offer and answer it.";
    action = { label: "Open", to: "/applications" };
  }
  return {
    id: a.id,
    jobId: a.job.id,
    title: a.job.title,
    company: a.job.company_name,
    days,
    stale: days >= rule.staleDays,
    who,
    step,
    action,
  };
}

/** Five stage columns; the longest wait is first in each. */
export function buildColumns(apps: ApplicationOut[], today: TodayOut, now: number): Column[] {
  return COLUMN_RULES.map((rule) => ({
    id: rule.id,
    label: rule.label,
    hue: rule.hue,
    cards: apps
      .filter((a) => !a.archived_at && rule.stages.includes(a.stage))
      .map((a) => cardFor(a, rule, today, now))
      .sort((x, y) => y.days - x.days),
  }));
}

export type Filter = "all" | "you" | "them" | "stale";

export function matches(card: Card, filter: Filter): boolean {
  return filter === "all" || (filter === "stale" ? card.stale : card.who === filter);
}

export type Tile = { label: string; value: string; note: string; truth: Truth; source: string };

// Stages that show someone answered after the application.
const ANSWERED: ApplicationOutStage[] = [
  "screening",
  "assessment",
  "interview",
  "offer",
  "negotiating",
  "accepted",
  "rejected",
];

/** Only numbers the applications list can give; a tile with no data is left out. */
export function metrics(
  apps: ApplicationOut[],
  today: TodayOut,
  now: number,
  /** The list was cut at the page limit: the numbers cover only the newest applications. */
  capped = false,
): Tile[] {
  const scope = capped ? ` Counted from your latest ${apps.length} applications.` : "";
  const tiles: Tile[] = [];
  const sent = apps.filter((a) => a.applied_at);
  const week = sent.filter((a) => now - Date.parse(a.applied_at!) < 7 * DAY).length;
  if (week > 0)
    tiles.push({
      label: "Applications this week",
      value: String(week),
      note: `In the last 7 days.${scope}`,
      truth: "Sure",
      source: "your applications",
    });
  const answered = sent.filter((a) => ANSWERED.includes(a.stage)).length;
  if (sent.length > 0)
    tiles.push({
      label: "Answered",
      value: `${answered} of ${sent.length}`,
      note:
        (sent.length < 10
          ? "Small sample: do not read much into it."
          : "Applications that moved past Applied.") + scope,
      truth: "Fairly sure",
      source: "stage changes",
    });
  if (today.counts.interviews_soon > 0)
    tiles.push({
      label: "Interviews, next 7 days",
      value: String(today.counts.interviews_soon),
      note: "Rounds on your calendar.",
      truth: "Sure",
      source: "your calendar",
    });
  return tiles;
}

export type BriefAction = {
  id: "legal" | "interview" | "replies" | "follow-up";
  title: string;
  detail: string;
  button: string;
  to: string;
};

const NEEDS_ANSWER = new Set(["recruiter_outreach", "info_request"]);
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** Recruiter mail that waits for an answer; needYou = the ones not tracked as an application yet.
 * A scam-risk mail is left out: it must not push the person to act. */
export function mailCounts(mail: MailMessageOut[]): { total: number; needYou: number } {
  const waiting = mail.filter((m) => NEEDS_ANSWER.has(m.category) && !isFlagged(m));
  return { total: waiting.length, needYou: waiting.filter((m) => !m.application).length };
}

/** True when no stage has a card: the board shows one slim line instead of empty columns. */
export const pipelineIsEmpty = (columns: Column[]): boolean =>
  columns.every((c) => c.cards.length === 0);

/** Up to 3 actions, most urgent first, each from a real list. Nothing here sends anything. */
export function buildBrief(today: TodayOut, mail: MailMessageOut[]): BriefAction[] {
  const all: BriefAction[] = [];
  const legal = today.legal_reconfirm?.items.length ?? 0;
  if (legal > 0)
    all.push({
      id: "legal",
      title: "Confirm your answers are still true",
      detail: `${plural(legal, "answer", "answers")} must be checked before any form uses them.`,
      button: "Review",
      to: "#legal-reconfirm",
    });
  const round = today.interviews_soon[0];
  if (round)
    all.push({
      id: "interview",
      title: `Get ready for ${round.job.company_name || round.job.title}`,
      detail: `${plural(today.counts.interviews_soon, "interview", "interviews")} in the next 7 days.`,
      button: "Open prep",
      to: "/applications?tab=interviews",
    });
  const { total, needYou } = mailCounts(mail);
  if (total > 0)
    all.push({
      id: "replies",
      title: `${plural(total, "recruiter message", "recruiter messages")}${needYou > 0 ? `, ${needYou} ${needYou === 1 ? "needs" : "need"} you` : ""}`,
      detail:
        needYou > 0
          ? "Recruiters wrote to you. The ones that need you are not in your applications yet."
          : "Recruiters wrote to you. Some may be answered already.",
      button: "Open Inbox",
      to: "/inbox",
    });
  const follow = today.follow_ups_due[0];
  if (follow)
    all.push({
      id: "follow-up",
      title: `Follow up with ${follow.company_name || follow.job_title}`,
      detail: follow.next_step,
      button: "Follow up",
      to: `/jobs/${follow.job_id}`,
    });
  return all.slice(0, 3);
}
