import type { DraftRtrHolder } from "@careeros/api-client";

const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

/** CO-RTR-02: the RTRs already given for this job, shown before replying and never in the draft.
 * A mail names a person, not always the vendor company, so the person decides. */
export function RtrHolders({ holders }: { holders: DraftRtrHolder[] }) {
  if (holders.length === 0) return null;
  const guess = holders.some((h) => !h.sure);
  return (
    <div role="note" aria-label="RTRs you already gave" className="flex flex-col gap-1 text-small">
      <p className="font-semibold">
        You already gave an RTR for this job{guess ? " or one that looks the same" : ""}:
      </p>
      <ul className="list-disc pl-5">
        {holders.map((h) => (
          <li key={`${h.vendor} ${h.signed_at}`}>
            <bdi>{h.vendor}</bdi>
            {h.end_client && (
              <>
                {" "}
                (end client <bdi>{h.end_client}</bdi>)
              </>
            )}
            , signed {day.format(new Date(h.signed_at))}
            {h.sure ? "" : " (maybe the same job)"}
          </li>
        ))}
      </ul>
      <p>
        If this mail is not from one of these vendors, do not give a second RTR: two can get you
        rejected by both.
      </p>
    </div>
  );
}
