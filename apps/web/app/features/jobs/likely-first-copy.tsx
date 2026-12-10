import { useGetLikelyFirstCopy } from "@careeros/api-client";

import { TAX_TERM_LABELS } from "../../lib/job-labels";
import { LoadError } from "../../lib/load-error";
import { moneyPer } from "./format";

/** Of the vendor copies of one opening, the one likely closest to the client: always a guess,
 *  with its reasons, and the highest rate seen per tax term (never the client's bill rate). */
export function LikelyFirstCopy({ jobId }: { jobId: string }) {
  const { data, error, refetch } = useGetLikelyFirstCopy(jobId);
  if (error) {
    return (
      <LoadError what="Likely closest to the client" error={error} onRetry={() => void refetch()} />
    );
  }
  if (!data || data.copies < 2) return null;
  const first = data.likely_first;
  const rates = data.highest_rates.map(
    (r) =>
      `${moneyPer({ amount: r.amount, currency: r.currency, period: "hour" })} ${TAX_TERM_LABELS[r.tax_term]}`,
  );
  return (
    <section aria-labelledby="likely-first" className="rounded-card border border-line p-4">
      <h3 id="likely-first" className="font-semibold">
        Likely closest to the client (a guess)
      </h3>
      <p>
        {first ? (
          <>
            <bdi>{first.vendor ?? "A vendor"}</bdi>: {data.reasons.join("; ")}.
          </>
        ) : (
          "No clear first copy: the signs disagree or are too weak."
        )}
      </p>
      {/* Book: research/notes/greencard/workflow.md:16, research/notes/minds/recruiters.md:26. */}
      {rates.length > 0 && (
        <p className="text-small">
          Highest rate seen: {rates.join(", ")}. The client's bill rate is likely higher.
        </p>
      )}
      <p className="text-small text-muted">
        Why a guess: mail can arrive late, and vendors also copy from job boards.
      </p>
    </section>
  );
}
