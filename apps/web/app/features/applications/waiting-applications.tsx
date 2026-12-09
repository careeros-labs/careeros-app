import { useGetMe, useListApplications } from "@careeros/api-client";
import { Link } from "react-router";

import type { BlockStatus } from "../../lib/block-status";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { STAGE_LABELS } from "../../lib/stages";

// The stages where the next move is the user's, with that move in plain words.
const NEXT_STEP = {
  saved: "Apply next",
  interview: "Get ready for the interview",
  offer: "Read the offer and decide",
  negotiating: "Answer the offer talks",
} as const;
const STAGES = [
  "saved",
  "interview",
  "offer",
  "negotiating",
] as const satisfies readonly (keyof typeof NEXT_STEP)[];

function useWaiting() {
  const flags = useGetMe().data?.flags;
  const waiting = useListApplications(
    { stage: [...STAGES], limit: 25 },
    { query: { enabled: flags?.tracker === true } },
  );
  return { off: flags !== undefined && !flags.tracker, waiting };
}

export function useWaitingStatus(): BlockStatus {
  const { off, waiting } = useWaiting();
  if (off) return "empty";
  if (waiting.isPending) return "loading";
  if (waiting.isError) return "error";
  return waiting.data.items.length > 0 ? "ready" : "empty";
}

export function WaitingApplications() {
  const { off, waiting } = useWaiting();
  if (off) return null;
  let body;
  if (waiting.isPending) body = <p className="text-muted">Loading your applications…</p>;
  else if (isForbidden(waiting.error)) body = <NoAccess />;
  else if (waiting.isError) {
    body = (
      <p role="alert">
        Your applications could not be loaded.{" "}
        <button
          type="button"
          onClick={() => void waiting.refetch()}
          className="font-medium underline"
        >
          Try again
        </button>
      </p>
    );
  } else if (waiting.data.items.length === 0) {
    body = <p className="text-muted">Nothing is waiting on you.</p>;
  } else {
    body = (
      <ul className="flex flex-col gap-2">
        {waiting.data.items.map((application) => {
          const step = STAGES.find((s) => s === application.stage);
          return (
            <li
              key={application.id}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl border border-line bg-surface p-4"
            >
              <Link to={`/jobs/${application.job.id}`} dir="auto" className="font-medium underline">
                {application.job.title}
              </Link>
              <bdi className="text-small text-muted">{application.job.company_name}</bdi>
              <span className="text-small text-muted">{STAGE_LABELS[application.stage]}</span>
              {step && <span className="ml-auto font-medium">{NEXT_STEP[step]}</span>}
            </li>
          );
        })}
      </ul>
    );
  }
  return (
    <section aria-labelledby="waiting-heading" className="flex flex-col gap-3">
      <h2 id="waiting-heading" className="text-h2 font-semibold">
        Applications waiting on you
      </h2>
      {body}
      <Link to="/applications" className="text-small text-primary underline">
        All applications
      </Link>
    </section>
  );
}
