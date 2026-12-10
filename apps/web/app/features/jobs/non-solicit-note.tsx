import type { NonSolicitNoteOut } from "@careeros/api-client";
import { Link } from "react-router";

/** One of your own contracts with a non-solicit names this job's client. Both names are shown as
 * written, because a name match can be wrong. A note only: the job stays open to you. */
export function NonSolicitNote({ notes }: { notes: NonSolicitNoteOut[] | undefined }) {
  return notes?.map((n) => (
    <div
      key={n.contract_id}
      role="note"
      aria-label="Non-solicit"
      className="rounded-card border border-line p-4 text-small"
    >
      This job names <bdi>{n.job_client}</bdi>; your{" "}
      {n.vendor && (
        <>
          <bdi>{n.vendor}</bdi>{" "}
        </>
      )}
      contract&apos;s client is <bdi>{n.contract_client}</bdi>. Its checklist marks Non-solicit as
      in the contract. The term length isn&apos;t recorded: check your contract.{" "}
      {n.vendor ? (
        <>
          Ask <bdi>{n.vendor}</bdi> first, or wait.
        </>
      ) : (
        "Ask the other side of that contract first, or wait."
      )}{" "}
      <Link
        to={`/money/contracts/${n.contract_id}#terms-heading`}
        className="text-primary underline"
      >
        Open the contract checklist
      </Link>
      . <span className="text-muted">Information, not legal advice.</span>
    </div>
  ));
}
