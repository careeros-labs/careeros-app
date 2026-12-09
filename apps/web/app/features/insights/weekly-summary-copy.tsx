import { Period, useGetInsights } from "@careeros/api-client";
import { useRef, useState } from "react";

import { SecondaryButton } from "../../components/button";

const count = (n: number) => `${n} ${n === 1 ? "application" : "applications"}`;

/** Counts only (no names, pay or percents), so the person can share them; CareerOS sends nothing. */
export function WeeklySummaryCopy() {
  const days = Period.NUMBER_30;
  // The same question the weekly review asks by default, so it is one request, not two.
  const insights = useGetInsights({ days });
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  if (!insights.data || insights.data.applied === 0) return null;

  const data = insights.data;
  const [lastWeek, thisWeek] = data.weekly.slice(-2);
  const text = [
    thisWeek && lastWeek
      ? `My job search this week: ${count(thisWeek.applied)} sent so far (last week: ${lastWeek.applied}).`
      : null,
    `In the last ${days} days: ${count(data.applied)} sent, ${data.applied_to_reply.numerator} got a reply, ${data.applied_to_interview.numerator} got an interview.`,
  ]
    .filter(Boolean)
    .join("\n");

  const copy = () =>
    navigator.clipboard.writeText(text).then(
      () => setCopied("yes"),
      () => {
        setCopied("no");
        box.current?.focus();
        box.current?.select();
      },
    );

  return (
    <section aria-labelledby="summary-copy-heading" className="mt-8 flex max-w-3xl flex-col gap-3">
      <h2 id="summary-copy-heading" className="text-h2 font-semibold">
        Weekly summary for a friend
      </h2>
      <label className="flex flex-col gap-1">
        Your weekly summary. Nothing is sent: copy it and share it yourself if you like. It has no
        company names, pay or contacts.
        <textarea
          ref={box}
          readOnly
          value={text}
          rows={3}
          className="rounded-xl border border-line-strong bg-surface px-3 py-2 font-sans"
        />
      </label>
      <div className="flex flex-wrap items-center gap-3">
        <SecondaryButton onClick={() => void copy()}>Copy weekly summary</SecondaryButton>
        <output className="text-small">
          {copied === "yes" && "Copied"}
          {copied === "no" && "Could not copy. The text is selected: copy it yourself."}
        </output>
      </div>
    </section>
  );
}
