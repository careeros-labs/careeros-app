import { type H1bGraceOut, useGetStatusClocks } from "@careeros/api-client";
import { Link } from "react-router";

import { type BlockStatus, blockStatus } from "../../lib/block-status";
import { dateText } from "../money/words";

/** Calm words for the count. The I-94 date can cut the 60 days short. */
export function graceWords(grace: H1bGraceOut) {
  if (grace.ended) {
    return grace.total_days < 60
      ? `Your grace period ended ${dateText(grace.ends_on)} (your I-94 date came first)`
      : `The 60 days ended ${dateText(grace.ends_on)}`;
  }
  if (grace.days_left === 0) return "Last day today";
  return `${grace.days_left} of ${grace.total_days} days left · ends ${dateText(grace.ends_on)}`;
}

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
        H-1B grace:{" "}
        {grace.ended || grace.days_left === 0
          ? graceWords(grace)
          : `${grace.days_left} of ${grace.total_days} days left`}
      </Link>
      <span className="text-muted"> · estimate</span>
    </p>
  );
}
