import { ApiError, type AssistantAskOut, useAskAssistant } from "@careeros/api-client";
import { type Ref, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../components/button";

const ERRORS: Record<string, string> = {
  usage_limit_reached: "You used today's AI allowance. Try again tomorrow.",
  ai_unavailable:
    "The local AI is not installed yet, or it is not running. Start it, then try again.",
  ai_broken_answer: "The local AI gave a broken answer. Try again.",
  not_configured: "The local AI is not installed yet. The assistant is off until it is.",
  ai_paused: "AI is paused in your settings.",
};

/** CareerOS Assistant (Cmd+J). It reads your records and writes drafts; it never sends anything. */
export function AssistantDialog({ ref }: { ref: Ref<HTMLDialogElement> }) {
  const id = useId();
  const [question, setQuestion] = useState("");
  const [shown, setShown] = useState<AssistantAskOut | null>(null);
  const ask = useAskAssistant({ mutation: { onSuccess: (reply) => setShown(reply) } });
  const failed =
    ask.error instanceof ApiError
      ? (ERRORS[ask.error.code] ?? "Something went wrong. Try again.")
      : ask.error
        ? "Something went wrong. Try again."
        : null;

  return (
    <dialog
      ref={ref}
      aria-label="CareerOS Assistant"
      className="mx-auto mt-[8vh] w-[min(40rem,calc(100%-2rem))] rounded-card border border-line bg-surface p-0 text-ink backdrop:bg-soft/80"
    >
      <form
        className="flex flex-col gap-3 p-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (question.trim() && !ask.isPending) ask.mutate({ data: { question } });
        }}
      >
        <h2 className="text-h2 font-semibold">CareerOS Assistant</h2>
        <p className="text-small text-muted">
          It looks at your jobs, applications, RTR log and vendors, and writes drafts. It never
          sends, applies or gives an RTR. It uses a free AI model on this computer.
        </p>
        <p className="text-small font-semibold">This is an AI tool; check facts before you act.</p>
        <label htmlFor={`${id}-q`} className="text-small font-semibold">
          Ask CareerOS
        </label>
        <textarea
          id={`${id}-q`}
          value={question}
          maxLength={2000}
          rows={3}
          placeholder="Show C2C Spark jobs over $75"
          onChange={(event) => setQuestion(event.target.value)}
          className="min-h-11 rounded-card border border-line-strong bg-surface p-2"
        />
        <div className="flex flex-wrap gap-2">
          <PrimaryButton type="submit" busy={ask.isPending}>
            Ask
          </PrimaryButton>
          <SecondaryButton onClick={(event) => event.currentTarget.closest("dialog")?.close()}>
            Close
          </SecondaryButton>
        </div>
        {ask.isPending && <output>Thinking…</output>}
        {failed && <p role="alert">{failed}</p>}
        {shown && !ask.isPending && !failed && <Answer shown={shown} />}
      </form>
    </dialog>
  );
}

function Answer({ shown }: { shown: AssistantAskOut }) {
  return (
    <section aria-label="Answer" className="flex flex-col gap-3 border-t border-line pt-3">
      <p>{shown.answer}</p>
      {shown.certainty && <p className="text-small text-muted">{shown.certainty}</p>}
      {shown.tools_used.length > 0 && (
        <div>
          <h3 className="text-small font-semibold">What I used</h3>
          <ul className="text-small text-muted">
            {shown.tools_used.map((used, index) => (
              <li key={index}>
                <code>{used.tool}</code>: {used.summary}
              </li>
            ))}
          </ul>
        </div>
      )}
      {shown.drafts.map((draft, index) => (
        <div key={index} className="flex flex-col gap-1">
          <label htmlFor={`draft-${index}`} className="text-small font-semibold">
            Draft: {draft.subject}
          </label>
          <textarea
            id={`draft-${index}`}
            readOnly
            rows={6}
            value={draft.body}
            className="rounded-card border border-line-strong bg-surface p-2"
          />
          <p className="text-small text-muted">
            Nothing was sent or saved. Copy it and change it first.
          </p>
        </div>
      ))}
    </section>
  );
}
