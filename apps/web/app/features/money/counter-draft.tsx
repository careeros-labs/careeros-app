import { useGetCounterDraft } from "@careeros/api-client";
import { type FormEvent, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";

const AMOUNT = /^[0-9]{1,7}(\.[0-9]{1,2})?$/;

/** CO-OFR-06: a draft reply asking for more, from the person's own numbers. Copied, never sent. */
export function CounterDraft({ offerId, offerRate }: { offerId: string; offerRate: string }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [ask, setAsk] = useState<string | undefined>(undefined);
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);
  const [problem, setProblem] = useState("");
  const draft = useGetCounterDraft(offerId, ask ? { ask } : undefined, {
    // The last draft stays on screen while a new number is worked out.
    query: { enabled: open, placeholderData: (previous) => previous },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const amount = typed.trim();
    if (!AMOUNT.test(amount) || Number(amount) <= Number(offerRate)) {
      return setProblem("A counter-offer asks for more than the offer. Type a higher number.");
    }
    setProblem("");
    setCopied(null);
    setAsk(amount);
  }

  return (
    <details className="text-small" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer">Draft a counter-offer</summary>
      <div className="flex flex-col gap-2 pt-2">
        {draft.isPending ? (
          open && <div aria-hidden="true" className="h-16 rounded-card bg-soft" />
        ) : draft.isError ? (
          <LoadError what="The draft" error={draft.error} onRetry={() => void draft.refetch()} />
        ) : (
          <>
            <section aria-label="Counter-offer draft">
              <p
                dir="auto"
                className="whitespace-pre-line rounded-2xl border border-line bg-surface p-3"
              >
                {draft.data.text}
              </p>
            </section>
            {draft.data.floor_worked_out && (
              <p className="text-muted">
                Your floor here is worked out from your rate in another tax term: an estimate.
              </p>
            )}
            {draft.data.walk_away && (
              <p className="text-muted">Only you see this: {draft.data.walk_away}</p>
            )}
            <form
              onSubmit={submit}
              className="flex flex-wrap items-end gap-2"
              aria-label="Ask for another number"
            >
              <label className="flex flex-col gap-1">
                Ask for (USD)
                <input
                  inputMode="decimal"
                  value={typed}
                  onChange={(e) => setTyped(e.target.value)}
                  className="min-h-11 w-32 rounded-full border border-line-strong bg-surface px-3"
                />
              </label>
              <SecondaryButton type="submit">Redo the draft</SecondaryButton>
              <SecondaryButton
                onClick={() =>
                  navigator.clipboard.writeText(draft.data.text).then(
                    () => setCopied("yes"),
                    () => setCopied("no"),
                  )
                }
              >
                Copy draft
              </SecondaryButton>
            </form>
            {problem && (
              <p role="alert" className="text-danger">
                {problem}
              </p>
            )}
            <output>
              {copied === "yes" && "Copied. Paste it into your reply; CareerOS sends nothing."}
              {copied === "no" && "Could not copy. Select the text and copy it yourself."}
            </output>
          </>
        )}
      </div>
    </details>
  );
}
