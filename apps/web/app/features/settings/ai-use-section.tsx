import { useGetUsage, useUpdateUsage, type UsageItem } from "@careeros/api-client";

import { Checkbox } from "../../components/checkbox";

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

// Counts and dates only: never credits or money.
function line(item: UsageItem): string {
  return `AI runs this month: ${item.used} of ${item.limit}. More from ${when.format(new Date(item.resets_at))}.`;
}

/** How many AI runs the person used this month (today is under Usage left today), and a switch that pauses all AI. */
export function AiUseSection() {
  const usage = useGetUsage();
  const pause = useUpdateUsage({ mutation: { onSuccess: () => void usage.refetch() } });

  let body;
  if (usage.isPending) body = <p className="text-muted">Loading…</p>;
  else if (usage.isError) {
    body = (
      <p role="alert">
        AI use could not be loaded.{" "}
        <button type="button" onClick={() => void usage.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else {
    const { ai_paused, ai_label, ai_reachable, items } = usage.data;
    body = (
      <>
        <p>
          AI: {ai_label}
          {ai_reachable === null
            ? ""
            : ai_reachable
              ? " (reachable)"
              : " (not reachable: is Ollama running?)"}
        </p>
        {items
          // Said once: today's count is a row of "Usage left today" below, with the other daily limits.
          .filter((item) => item.period !== "day")
          .map((item) => (
            <p key={item.period}>{line(item)}</p>
          ))}
        <Checkbox
          label="Pause AI"
          checked={ai_paused}
          onChange={(value) => pause.mutate({ data: { ai_paused: value } })}
        />
        {pause.isError && (
          <p role="alert" className="text-danger">
            Could not change this. Try again.
          </p>
        )}
        {ai_paused && (
          <p>
            AI is paused. CareerOS starts no AI work, like tailoring, until you turn it back on.
          </p>
        )}
      </>
    );
  }

  return (
    <section aria-labelledby="ai-use-heading" className="flex flex-col items-start gap-2">
      <h2 id="ai-use-heading" className="text-h2 font-semibold">
        AI use
      </h2>
      <p className="text-muted">
        Each tailored resume is one AI run. Runs stopped before the AI was called do not count.
      </p>
      {body}
    </section>
  );
}
