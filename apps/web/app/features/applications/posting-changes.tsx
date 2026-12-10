import { type PostingChangeOut, useGetPostingChanges } from "@careeros/api-client";
import { useId } from "react";

import { dateText } from "../money/words";

const LABEL: Record<PostingChangeOut["field"], string> = {
  pay: "Pay",
  workplace: "Place",
  tax_terms: "Tax terms",
  status: "Status",
};
const DAY_MS = 86_400_000;

const stated = (value: string | null) => value ?? "not stated";

/** Whole UTC days from one date to another: the app counts days in UTC. */
const daysBetween = (from: string, to: string) =>
  Math.round((Date.parse(to.slice(0, 10)) - Date.parse(from.slice(0, 10))) / DAY_MS);

function afterApplying(appliedAt: string | null, seen: string) {
  if (!appliedAt) return "";
  const days = daysBetween(appliedAt, seen);
  if (days < 0) return "";
  if (days === 0) return ", the day you applied";
  return `, ${days} ${days === 1 ? "day" : "days"} after you applied`;
}

function Side({
  when,
  value,
  quote,
}: {
  when: string;
  value: string | null;
  quote: string | null;
}) {
  const words = quote ?? value;
  return (
    <span className="text-small">
      {when}: {words ? <bdi>“{words}”</bdi> : "not stated"}
    </span>
  );
}

/** Pay, place, tax terms and open/closed: the posting kept when the person applied against now. */
export function PostingChanges({ applicationId }: { applicationId: string }) {
  const id = useId();
  const found = useGetPostingChanges(applicationId);

  let body;
  if (found.isPending) body = <p className="text-muted">Comparing the posting…</p>;
  else if (found.isError) body = <p role="alert">The posting could not be compared.</p>;
  else if (!found.data.has_copy) {
    body = <p className="text-muted">No copy from when you applied, so nothing to compare.</p>;
  } else {
    const {
      applied_at: appliedAt,
      checked_at: checkedAt,
      board_unchecked_since: uncheckedSince,
      changes,
    } = found.data;
    const fields = changes.filter((change) => change.field !== "status");
    const closed = changes.some((change) => change.field === "status");
    const applied = appliedAt ? dateText(appliedAt) : "";
    const now = checkedAt ? dateText(checkedAt) : "";
    body = (
      <>
        {uncheckedSince && (
          <p>
            We could not check this board since {dateText(uncheckedSince)}, so we do not know if the
            posting is still open.
          </p>
        )}
        {changes.length === 0 && !uncheckedSince && (
          <p className="text-muted">
            No change to pay, place, tax terms or status since you applied ({applied}).
          </p>
        )}
        {closed && checkedAt && (
          <p>
            This posting looks closed: last seen open {now}
            {afterApplying(appliedAt, checkedAt)}.
          </p>
        )}
        {fields.length > 0 && (
          <>
            <p>
              The posting changed since you applied:{" "}
              {fields.map((change, i) => (
                <span key={change.field}>
                  {i > 0 && ", "}
                  {LABEL[change.field].toLowerCase()} <bdi>{stated(change.before)}</bdi> →{" "}
                  <bdi>{stated(change.after)}</bdi>
                </span>
              ))}
              , {now}.
            </p>
            <ul aria-label="What changed" className="flex flex-col gap-2">
              {fields.map((change) => (
                <li
                  key={change.field}
                  className="flex flex-col gap-0.5 border-l-2 border-line pl-3"
                >
                  <strong className="font-medium">{LABEL[change.field]}</strong>
                  <Side
                    when={`When you applied (${applied})`}
                    value={change.before}
                    quote={change.before_quote}
                  />
                  <Side when={`Now (${now})`} value={change.after} quote={change.after_quote} />
                </li>
              ))}
            </ul>
          </>
        )}
      </>
    );
  }

  return (
    <section aria-labelledby={id} className="flex flex-col gap-2 rounded-2xl bg-soft p-3">
      <h3 id={id} className="font-semibold">
        The posting since you applied
      </h3>
      {body}
    </section>
  );
}
