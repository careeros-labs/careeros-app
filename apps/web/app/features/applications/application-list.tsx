import type { ApplicationOut, FollowUpOut } from "@careeros/api-client";
import { Link } from "react-router";

import { daysAgo } from "../../lib/days-ago";
import { STAGE_LABELS } from "../../lib/stages";
import { LogoTile } from "../../components/logo-tile";
import { STAGES } from "./stage-groups";
import { StageHeading } from "./stage-heading";
import { StageSelect } from "./stage-select";

type Stage = ApplicationOut["stage"];

const shortDay = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });
const day = (iso: string) => shortDay.format(new Date(iso));

// Closed stages: the row says "Closed" and why, in grey (a no is normal, never red).
const CLOSED_WHY: Partial<Record<Stage, string>> = {
  rejected: "Not selected",
  withdrawn: "You withdrew",
  ghosted: "No reply",
  accepted: "Accepted",
};

const OPEN_STEP: Partial<Record<Stage, string>> = {
  screening: "Prepare for the screening call",
  assessment: "Complete the assessment",
  interview: "Prepare for the interview",
  offer: "Decide on the offer",
  negotiating: "Agree the terms",
};

/** The next step and its reason, from real data only: the stage, its dates and a due follow-up. */
export function nextStep(
  application: ApplicationOut,
  followUp: FollowUpOut | undefined,
  now: Date,
  listedAbove = false,
): { step: string; reason: string } {
  const { stage, stage_changed_at: changed } = application;
  const closed = CLOSED_WHY[stage];
  // stage_changed_at is when the stage was set here; an import sets it on the import day.
  if (closed) return { step: "Closed", reason: `${closed} · marked ${day(changed)}` };
  if (followUp && listedAbove) {
    // Said once: the Follow-ups panel above has the action and the date; the row keeps the stage fact.
    return { step: "See Follow-ups above", reason: nextStep(application, undefined, now).reason };
  }
  if (followUp) {
    const reason = `No reply since ${day(followUp.last_activity_at)}`;
    if (followUp.reason === "maybe_ghosted") {
      return { step: "Follow up, or set the stage to No reply", reason };
    }
    const today = now.toISOString().slice(0, 10);
    // due_on is a plain date; noon keeps it on the same day in any time zone.
    const when = followUp.due_on <= today ? "today" : `on ${day(`${followUp.due_on}T12:00:00Z`)}`;
    return { step: `Follow up ${when}`, reason };
  }
  if (stage === "saved") return { step: "Apply", reason: `Saved ${daysAgo(changed, now)}` };
  if (stage === "applied" || stage === "submitted_by_vendor") {
    return {
      step: "Wait for a reply",
      reason: `${STAGE_LABELS[stage]} ${day(application.applied_at ?? changed)}`,
    };
  }
  return {
    step: OPEN_STEP[stage] ?? "Keep going",
    reason: `${STAGE_LABELS[stage]} · marked ${day(changed)}`,
  };
}

type ListProps = {
  items: ApplicationOut[];
  /** Where the item opens beside a narrow list (?open=<id>). */
  openHref: (id: string) => string;
  followUps: FollowUpOut[];
  /** The Follow-ups panel is on the screen, so a row never repeats its facts. */
  panelShown: boolean;
  onMoved: (updated: ApplicationOut, from: Stage) => void;
  now: Date;
};

/** One calm list, grouped by stage in pipeline order. No counts: more pages may not be loaded yet. */
export function ApplicationsList({
  items,
  openHref,
  followUps,
  panelShown,
  onMoved,
  now,
}: ListProps) {
  const due = new Map(followUps.map((f) => [f.application_id, f]));
  return (
    <div className="flex flex-col gap-6">
      {STAGES.filter((stage) => items.some((a) => a.stage === stage)).map((stage) => (
        <section key={stage} aria-labelledby={`stage-${stage}`} className="flex flex-col gap-2">
          <StageHeading stage={stage} id={`stage-${stage}`}>
            {STAGE_LABELS[stage]}
          </StageHeading>
          <ul className="flex flex-col gap-2">
            {items
              .filter((a) => a.stage === stage)
              .map((application) => (
                <Row
                  key={application.id}
                  application={application}
                  next={nextStep(application, due.get(application.id), now, panelShown)}
                  openHref={openHref(application.id)}
                  onMoved={onMoved}
                />
              ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function Row({
  application,
  next,
  openHref,
  onMoved,
}: {
  application: ApplicationOut;
  next: { step: string; reason: string };
  openHref: string;
  onMoved: ListProps["onMoved"];
}) {
  const { job } = application;
  return (
    <li
      data-list-item={application.id}
      className="flex flex-col gap-2 rounded-card border border-line bg-surface p-3 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex min-w-0 items-center gap-3">
        {job.company_name && <LogoTile name={job.company_name} />}
        <div className="flex min-w-0 flex-col gap-1">
          <span>
            <Link
              to={openHref}
              aria-label={`Open ${job.title}`}
              className="font-semibold underline-offset-2 hover:underline"
            >
              <bdi>{job.title}</bdi>
            </Link>
            <span className="text-small text-muted">
              {" · "}
              <bdi>{job.company_name ?? "Company not stated"}</bdi>
            </span>
          </span>
          <span className="text-small text-muted">
            {next.step === "Closed" ? (
              <>
                <span className="mr-1 rounded-full bg-neutral-bg px-2 font-semibold text-neutral">
                  Closed
                </span>
                {next.reason}
              </>
            ) : (
              `Next: ${next.step} · ${next.reason}`
            )}
          </span>
        </div>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <Link
          to={`/jobs/${job.id}`}
          className="inline-flex min-h-11 items-center font-medium text-primary underline"
        >
          See the job<span className="sr-only">: {job.title}</span>
        </Link>
        <StageSelect application={application} onMoved={onMoved} />
      </div>
    </li>
  );
}
