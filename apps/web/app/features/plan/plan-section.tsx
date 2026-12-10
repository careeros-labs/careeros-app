import type { WeeklyPlanOut, WeekOut } from "@careeros/api-client";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { DayPlan } from "./day-plan";
import { PlanTargets } from "./plan-targets";
import { usePlan } from "./use-plan";

const shortDate = new Intl.DateTimeFormat("en", { day: "numeric", month: "short" });

function count(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

function WeekLine({ week }: { week: WeekOut }) {
  const target = week.applications_target;
  return (
    <>
      <p className="font-medium">
        {target === null
          ? `${count(week.applied, "application")} sent this week. No weekly target yet.`
          : `${week.applied} of ${count(target, "application")} sent this week.`}
      </p>
      <p className="text-muted">
        {count(week.replies, "reply", "replies")} and {count(week.interviews, "interview")} since
        Monday.
        {week.messages_target !== null &&
          ` ${count(week.messages_target, "message")} planned; CareerOS does not count sent messages yet, so keep your own tally.`}
      </p>
    </>
  );
}

function Findable({
  plan,
  onAnswer,
}: {
  plan: WeeklyPlanOut;
  onAnswer: (a: "done" | "snooze") => void;
}) {
  const { due, snoozed_until: snoozed } = plan.findable;
  if (!due) {
    return snoozed ? (
      <p className="text-small text-muted">
        Next profile reminder after {shortDate.format(new Date(snoozed))}.
      </p>
    ) : null;
  }
  return (
    <section
      aria-labelledby="findable-heading"
      className="flex flex-col gap-2 rounded-card bg-soft p-4"
    >
      <h3 id="findable-heading" className="font-semibold">
        Be findable
      </h3>
      <p>
        Recruiters search Dice and LinkedIn for fresh profiles. Update yours (title, rate, start
        date) every two weeks.
      </p>
      <div className="flex flex-wrap gap-2">
        <SecondaryButton onClick={() => onAnswer("done")}>I refreshed them</SecondaryButton>
        <SecondaryButton onClick={() => onAnswer("snooze")}>Remind me in 7 days</SecondaryButton>
      </div>
    </section>
  );
}

function ShareWeek({ text }: { text: string }) {
  const [status, setStatus] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setStatus("Copied. Paste it in a message to a friend.");
    } catch {
      setStatus("Could not copy. Select the text and copy it.");
    }
  }
  return (
    <div className="flex flex-col items-start gap-2">
      <h3 className="font-semibold">Share your week</h3>
      <p className="rounded-card border border-line p-3">{text}</p>
      <SecondaryButton onClick={() => void copy()}>Copy summary</SecondaryButton>
      <output className="text-small text-muted">
        {status || "Nothing is sent: you choose who sees it."}
      </output>
    </div>
  );
}

/** The week's target against real counts, today's tasks, and small calm reminders. */
export function PlanSection({ showIdeas = true }: { showIdeas?: boolean } = {}) {
  const { plan, save, markFindable, failed } = usePlan();
  let body;
  if (plan.isPending) body = <p className="text-muted">Loading your plan…</p>;
  else if (plan.isError) {
    body = <LoadError what="Your plan" error={plan.error} onRetry={() => void plan.refetch()} />;
  } else {
    const data = plan.data;
    body = (
      <>
        <WeekLine week={data.week} />
        <p className="text-muted">{data.rejection_line}</p>
        <h3 className="font-semibold">
          Today{data.day.minutes !== null && `: ${data.day.minutes} minutes`}
        </h3>
        <DayPlan day={data.day} onSave={save} showIdeas={showIdeas} />
        <Findable plan={data} onAnswer={markFindable} />
        <ShareWeek text={data.weekly_summary} />
        <details open={data.week.applications_target === null}>
          <summary className="cursor-pointer font-medium">Change targets</summary>
          <div className="pt-3">
            <PlanTargets plan={data} onSave={save} />
          </div>
        </details>
        {failed && <p role="alert">Could not save your plan. Try again.</p>}
      </>
    );
  }
  return (
    <section aria-labelledby="plan-heading" className="flex flex-col gap-3">
      <h2 id="plan-heading" className="text-h2 font-semibold">
        Your plan
      </h2>
      {body}
    </section>
  );
}
