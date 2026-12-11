import { useGetTodayDigest } from "@careeros/api-client";
import { useId } from "react";

const day = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });

/** The newest daily digest: its title carries the cost, an estimate. Nothing before the first one. */
export function DigestCard() {
  const heading = useId();
  const digest = useGetTodayDigest();
  if (!digest.data) return null;
  return (
    <section aria-labelledby={heading} className="rounded-card border border-line p-4">
      <h2 id={heading} className="font-semibold">
        Your daily digest
      </h2>
      <p>
        {digest.data.title}
        {digest.data.decisions > 0 && " (an estimate)"}
      </p>
      <p className="text-small text-muted">
        Made for {day.format(new Date(digest.data.local_date))}
      </p>
    </section>
  );
}
