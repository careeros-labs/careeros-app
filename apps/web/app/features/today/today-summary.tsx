import { type RoundNudge, type TodayOut, useGetMe, useGetToday } from "@careeros/api-client";
import { Link } from "react-router";

import { useSetupStatus } from "../profile/setup-block";

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const TWO_DAYS = 2 * 86_400_000;

/** One note by name ("Thank-you note to Acme is ready to send"), several as a count. */
function nudgeText(nudges: RoundNudge[]): string {
  const [one] = nudges;
  if (nudges.length === 1 && one)
    return `${one.kind === "thank_you" ? "Thank-you" : "Follow-up"} note to ${one.job.company_name || one.job.title} is ready to send`;
  return `${nudges.length} notes to send after interviews`;
}

type Fact = { text: string; own: boolean };

/** The API counts before it caps each list, so say so when fewer are shown below. */
function counted(n: number, shown: number, one: string, many: string, word: string): string {
  return plural(n, one, many) + (n > shown ? ` (${word} ${shown} below)` : "");
}

/**
 * Up to 3 facts and the one next step, all from the Today answer. Most urgent first; a zero count is left out.
 * It is empty only when nothing on the page asks for anything. setupDue: "Finish setting up" is showing.
 */
export function summarise(
  today: TodayOut,
  { now = Date.now(), setupDue = false }: { now?: number; setupDue?: boolean } = {},
): { facts: Fact[]; next: string | null } {
  const c = today.counts;
  const legal = today.legal_reconfirm?.items.length ?? 0;
  const debriefs = c.debriefs_due ?? 0;
  const reviews = c.reviews_due ?? 0;
  const nudges = today.round_nudges ?? [];
  // own: the person's own records ("Sure"); otherwise our reading of public postings ("Fairly sure").
  const all: (Fact | false)[] = [
    legal > 0 && {
      text: plural(legal, "answer to confirm is still true", "answers to confirm are still true"),
      own: true,
    },
    c.interviews_soon > 0 && {
      text: counted(
        c.interviews_soon,
        today.interviews_soon.length,
        "interview in the next 7 days",
        "interviews in the next 7 days",
        "first",
      ),
      own: true,
    },
    debriefs > 0 && {
      text: plural(
        debriefs,
        "interview to write the questions down for",
        "interviews to write the questions down for",
      ),
      own: true,
    },
    nudges.length > 0 && { text: nudgeText(nudges), own: true },
    c.follow_ups_due > 0 && {
      text: counted(
        c.follow_ups_due,
        today.follow_ups_due.length,
        "follow-up due",
        "follow-ups due",
        "first",
      ),
      own: true,
    },
    reviews > 0 && {
      text: plural(reviews, "question to go over again", "questions to go over again"),
      own: true,
    },
    c.saved_not_applied > 0 && {
      text: counted(
        c.saved_not_applied,
        today.saved_not_applied.length,
        "saved job not applied to",
        "saved jobs not applied to",
        "first",
      ),
      own: true,
    },
    c.maybe_ghosted > 0 && {
      text: plural(
        c.maybe_ghosted,
        "application with no reply for a while",
        "applications with no reply for a while",
      ),
      own: true,
    },
    c.new_matches > 0 && {
      text: counted(
        c.new_matches,
        today.new_matches.length,
        "new job that fits you",
        "new jobs that fit you",
        "best",
      ),
      own: false,
    },
    setupDue && { text: "your setup is not finished", own: true },
  ];
  const facts = all.filter((f) => f !== false).slice(0, 3);
  const followUp = today.follow_ups_due[0];
  const round = today.interviews_soon[0];
  const roundName = round && (round.job.company_name || round.job.title);
  const soon = round && Date.parse(round.starts_at) - now <= TWO_DAYS;
  let next: string | null = null;
  if (legal > 0) next = "Start by confirming your answers are still true.";
  else if (soon) next = `Get ready for ${roundName}'s interview.`;
  else if (followUp)
    next = `Start with ${followUp.company_name || followUp.job_title}: send the follow-up.`;
  else if (round) next = `Get ready for ${roundName}'s interview.`;
  else if (debriefs > 0) next = "Write down which questions they asked.";
  else if (nudges.length > 0) next = "Send your thank-you or follow-up note.";
  else if (reviews > 0) next = "Go over the questions that felt weak.";
  else if (c.saved_not_applied > 0) next = "Look at your saved jobs below.";
  else if (c.new_matches > 0) next = "Start with the new jobs below.";
  else if (setupDue) next = "Finish setting up below.";
  return { facts, next };
}

export function TodaySummary() {
  // Same gate as the other Today blocks, so one request serves them all.
  const flags = useGetMe().data?.flags;
  const today = useGetToday({ query: { enabled: flags !== undefined } });
  const setupDue = useSetupStatus().status === "ready";
  if (!today.data) return null;
  const { facts, next } = summarise(today.data, { setupDue });
  const empty = facts.length === 0;
  return (
    <section
      aria-label="Today in one line"
      className="rounded-2xl border border-line bg-surface p-4"
    >
      <p className="text-h2 font-semibold">
        {empty ? "Nothing needs you right now." : `${facts.map((f) => f.text).join(", ")}.`}
      </p>
      <p className="mt-1 text-body text-ink">
        {empty ? (
          <>
            Nothing is due and no new job fits yet.{" "}
            <Link to="/jobs" className="underline">
              Look through Jobs
            </Link>{" "}
            or add an application to fill this page.
          </>
        ) : (
          next
        )}
      </p>
      {!empty && (
        <p className="mt-1 text-small text-muted">
          {facts.some((f) => f.own) && "Sure: counted from your own records. "}
          {facts.some((f) => !f.own) && "Fairly sure: new jobs are our reading of public postings."}
        </p>
      )}
    </section>
  );
}
