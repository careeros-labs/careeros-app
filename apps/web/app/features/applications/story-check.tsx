import {
  type StoryCheckDifference,
  type StoryCheckDifferenceField,
  type StoryCheckValueSource,
  useGetStoryCheck,
} from "@careeros/api-client";
import { useId } from "react";

import { dateText } from "../money/words";

// Record<...> makes the compiler fail when the API adds a value we have no words for.
const FIELD_LABELS: Record<StoryCheckDifferenceField, string> = {
  rate: "Rate",
  tax_term: "Tax term",
  client: "End client",
  duration: "Length",
  start: "Start date",
  availability: "Availability",
};
const SOURCE_LABELS: Record<StoryCheckValueSource, string> = {
  vendor_mail: "the vendor's mail",
  rtr: "the RTR",
  submit_card: "your submit card",
  offer: "the offer",
  contract: "the contract",
};

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const joined = (words: string[]) =>
  words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

function Difference({ item }: { item: StoryCheckDifference }) {
  const id = useId();
  const label = FIELD_LABELS[item.field];
  return (
    <li aria-labelledby={id} className="flex flex-col gap-1 border-l-2 border-line pl-3">
      <strong id={id} className="font-medium">
        {item.level === "differs" ? `${label} differs` : `${label}: not in every paper`}
      </strong>
      <ul className="flex flex-col gap-0.5">
        {item.values.map((value, n) => (
          <li key={n}>
            {sentence(SOURCE_LABELS[value.source])}
            {value.vendor && (
              <>
                {" "}
                (<bdi>{value.vendor}</bdi>)
              </>
            )}
            {value.at && `, ${dateText(value.at)}`}: <bdi>“{value.quote}”</bdi>
          </li>
        ))}
      </ul>
      {item.different_tax_terms && (
        <p className="text-small text-muted">
          These are different tax terms, so the rates are not like for like.
        </p>
      )}
      {item.missing_in.length > 0 && (
        <p className="text-small text-muted">
          Not stated in {joined(item.missing_in.map((source) => SOURCE_LABELS[source]))}.
        </p>
      )}
    </li>
  );
}

/** Do the vendor's mail, the RTR, the offer and the contract tell the same story? A warning only. */
export function StoryCheckPanel({ applicationId }: { applicationId: string }) {
  const id = useId();
  const check = useGetStoryCheck(applicationId);

  let body;
  if (check.isPending) body = <p className="text-muted">Reading your papers…</p>;
  else if (check.isError) {
    body = (
      <p role="alert">
        The check could not be loaded.{" "}
        <button type="button" onClick={() => void check.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else {
    const { differences, sources_read: read, not_checked: skipped } = check.data;
    const papers = joined(read.map((source) => SOURCE_LABELS[source]));
    body = (
      <>
        {read.length < 2 ? (
          <p className="text-muted">
            Nothing to compare yet. Add the RTR or the offer for this job to check them against each
            other.
          </p>
        ) : differences.length === 0 ? (
          <p>All papers agree: {papers} say the same.</p>
        ) : (
          <>
            <p>
              Compared {papers}. This is only a warning: check with the vendor, then you decide.
            </p>
            <ul aria-label="What the papers say" className="flex flex-col gap-3">
              {differences.map((item) => (
                <Difference key={item.field} item={item} />
              ))}
            </ul>
          </>
        )}
        {skipped.includes("availability") && (
          <p className="text-small text-muted">
            Availability is not checked: CareerOS does not keep the date you gave each vendor.
          </p>
        )}
      </>
    );
  }

  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 rounded-2xl bg-soft p-3">
      <h3 id={id} className="font-semibold">
        Same story check
      </h3>
      {body}
    </section>
  );
}
