import { useGetStatusClocks } from "@careeros/api-client";
import { Link } from "react-router";

import { type BlockStatus, blockStatus } from "../../lib/block-status";
import { dateText } from "../money/words";

/** Where the line stands, so "done for today" waits until it is known. */
export function useH1bGraceStatus(): BlockStatus {
  const status = useGetStatusClocks();
  // A small optional line: if it cannot load, it must not hold back "done for today".
  return status.isError ? "empty" : blockStatus(status, status.data?.h1b_grace ? 1 : 0);
}

/** One calm line, only for a person on H-1B who saved a last day of work. An estimate. */
export function H1bGraceLine() {
  const grace = useGetStatusClocks().data?.h1b_grace;
  if (!grace) return null;
  return (
    <p>
      <Link to="/me/status" className="font-medium text-primary underline">
        {grace.ended
          ? `H-1B grace: the 60 days ended ${dateText(grace.ends_on)}`
          : `H-1B grace: ${grace.days_left} of ${grace.total_days} days left`}
      </Link>
      <span className="text-muted"> · estimate</span>
    </p>
  );
}
