import { type TodayOut, useGetMe, useGetToday } from "@careeros/api-client";
import { Link } from "react-router";

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** Up to 3 facts and the one next step, all from the Today answer. A fact with a zero count is left out. */
export function summarise(today: TodayOut): {
  facts: { text: string; own: boolean }[];
  next: string | null;
} {
  const c = today.counts;
  // own: the person's own records ("Sure"); otherwise our reading of public postings ("Fairly sure").
  const facts = [
    c.interviews_soon > 0 && {
      text: plural(
        c.interviews_soon,
        "interview in the next 7 days",
        "interviews in the next 7 days",
      ),
      own: true,
    },
    c.follow_ups_due > 0 && {
      text: plural(c.follow_ups_due, "follow-up due", "follow-ups due"),
      own: true,
    },
    c.new_matches > 0 && {
      text: plural(c.new_matches, "new job that fits you", "new jobs that fit you"),
      own: false,
    },
  ].filter((f) => f !== false);
  const followUp = today.follow_ups_due[0];
  const round = today.interviews_soon[0];
  let next: string | null = null;
  if (followUp)
    next = `Start with ${followUp.company_name || followUp.job_title}: send the follow-up.`;
  else if (round) next = `Get ready for ${round.job.company_name || round.job.title}'s interview.`;
  else if (c.new_matches > 0) next = "Start with the new jobs below.";
  return { facts, next };
}

export function TodaySummary() {
  // Same gate as the other Today blocks, so one request serves them all.
  const flags = useGetMe().data?.flags;
  const today = useGetToday({ query: { enabled: flags !== undefined } });
  if (!today.data) return null;
  const { facts, next } = summarise(today.data);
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
          {facts.some((f) => f.own) &&
            "Sure: interviews and follow-ups come from your own records. "}
          {facts.some((f) => !f.own) && "Fairly sure: new jobs are our reading of public postings."}
        </p>
      )}
    </section>
  );
}
