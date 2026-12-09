import { Link } from "react-router";

import { type BlockStatus, blockStatus } from "../../lib/block-status";
import { LoadError } from "../../lib/load-error";
import { InterviewCard } from "./interviews-tab";
import { useTrackerToday } from "./waiting-applications";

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
      <ul className="flex flex-col gap-3">
        {rounds.map((round) => (
          <li key={round.id}>
            <InterviewCard interview={round} />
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
      <Link to="/applications?tab=interviews" className="text-small text-primary underline">
        All interviews
      </Link>
    </section>
  );
}
