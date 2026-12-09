import type { InterviewOutFormat, InterviewOutRoundType } from "@careeros/api-client";
import { Link } from "react-router";

import { type BlockStatus, blockStatus } from "../../lib/block-status";
import { LoadError } from "../../lib/load-error";
import { useTrackerToday } from "./waiting-applications";

const ROUND_LABELS: Record<InterviewOutRoundType, string> = {
  vendor_screen: "Vendor screen",
  prime_screen: "Prime vendor screen",
  client_technical: "Client technical round",
  client_coding: "Client coding round",
  client_manager: "Client manager round",
  client_panel: "Client panel",
  hr_final: "HR final round",
  other: "Interview",
};
const FORMAT_LABELS: Record<NonNullable<InterviewOutFormat>, string> = {
  phone: "Phone",
  video: "Video",
  onsite: "On site",
};
// In the person's own time zone.
const when = new Intl.DateTimeFormat("en", {
  weekday: "short",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

function useComingUp() {
  const { off, today } = useTrackerToday();
  return { off, today, rounds: today.data?.interviews_soon ?? [] };
}

export function useComingUpStatus(): BlockStatus {
  const { off, today, rounds } = useComingUp();
  return off ? "empty" : blockStatus(today, rounds.length);
}

export function ComingUp() {
  const { off, today, rounds } = useComingUp();
  if (off) return null;
  let body;
  if (today.isPending) body = <p className="text-muted">Loading your interviews…</p>;
  else if (today.isError) {
    body = (
      <LoadError what="Your interviews" error={today.error} onRetry={() => void today.refetch()} />
    );
  } else if (rounds.length === 0) {
    body = <p className="text-muted">No interviews in the next 7 days.</p>;
  } else {
    body = (
      <ul className="flex flex-col gap-2">
        {rounds.map((round) => (
          <li
            key={round.id}
            className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl border border-line bg-surface p-4"
          >
            <Link to={`/jobs/${round.job.id}`} dir="auto" className="font-medium underline">
              {round.job.title}
            </Link>
            <bdi className="text-small text-muted">{round.job.company_name}</bdi>
            <span className="text-small text-muted">
              {[ROUND_LABELS[round.round_type], round.format && FORMAT_LABELS[round.format]]
                .filter(Boolean)
                .join(" · ")}
            </span>
            <time dateTime={round.starts_at} className="ml-auto font-medium">
              {when.format(new Date(round.starts_at))}
            </time>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <section aria-labelledby="coming-up-heading" className="flex flex-col gap-3">
      <h2 id="coming-up-heading" className="text-h2 font-semibold">
        Coming up
      </h2>
      {body}
    </section>
  );
}
