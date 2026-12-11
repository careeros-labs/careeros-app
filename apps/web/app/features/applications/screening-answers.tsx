import { type ScreeningDraftOut, useDraftScreeningAnswers } from "@careeros/api-client";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton } from "../../components/button";

type Certainty = NonNullable<ScreeningDraftOut["certainty"]>;

// Record<...> makes the compiler fail when the API adds a value we have no words for.
const CERTAINTY: Record<Certainty, string> = {
  sure: "Sure",
  fairly_sure: "Fairly sure",
  estimate: "Estimate",
};
const WHY: Record<Certainty, string> = {
  sure: "your own confirmed words",
  fairly_sure: "from a story you have not confirmed yet",
  estimate: "reworded by the model on this Mac; check every fact against the quotes",
};

function Draft({ draft }: { draft: ScreeningDraftOut }) {
  const id = useId();
  const [text, setText] = useState(draft.text ?? "");
  return (
    <li className="flex flex-col gap-2 rounded-xl bg-soft p-3">
      <strong id={id}>
        <bdi>{draft.question}</bdi>
      </strong>
      {draft.kind === "legal" && (
        <p>
          Not drafted here: this is a legal or work-status question. Answer it yourself, or from
          your saved legal answers.
        </p>
      )}
      {draft.kind === "no_evidence" && (
        <p>
          None of your stories fits this question (or a fitting line is longer than the limit).
          Write it yourself, or add a story in Evidence.
        </p>
      )}
      {draft.kind === "answer" && draft.certainty && (
        <>
          <span className="text-small font-semibold">
            {CERTAINTY[draft.certainty]}: {WHY[draft.certainty]}
          </span>
          <textarea
            aria-labelledby={id}
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={4}
            className="rounded-xl border border-line-strong bg-surface p-3"
          />
          <ul aria-label="Your lines this comes from" className="flex flex-col gap-1">
            {draft.evidence.map((line) => (
              <li key={`${line.id}-${line.quote}`} className="text-small text-muted">
                From your story: <bdi>“{line.quote}”</bdi>
              </li>
            ))}
          </ul>
        </>
      )}
    </li>
  );
}

/** Draft answers to the form's screening questions from your own stories. Nothing is sent. */
export function ScreeningAnswers({ applicationId }: { applicationId: string }) {
  const id = useId();
  const [questions, setQuestions] = useState("");
  const draft = useDraftScreeningAnswers();

  function submit(event: FormEvent) {
    event.preventDefault();
    const list = questions
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line.length >= 3);
    if (list.length) {
      draft.mutate({ applicationId, data: { questions: list.map((question) => ({ question })) } });
    }
  }

  return (
    <section aria-label="Screening questions" className="flex flex-col gap-2">
      <h3 className="font-semibold">Screening questions</h3>
      <form onSubmit={submit} className="flex flex-col gap-2">
        <label htmlFor={id} className="flex flex-col gap-1">
          Paste the form&apos;s questions, one per line
        </label>
        <textarea
          id={id}
          value={questions}
          onChange={(event) => setQuestions(event.target.value)}
          rows={4}
          className="rounded-xl border border-line-strong bg-surface p-3"
        />
        <PrimaryButton type="submit" disabled={draft.isPending}>
          Draft answers from my stories
        </PrimaryButton>
      </form>
      {draft.isError && <p role="alert">Could not draft answers. Try again.</p>}
      {draft.data && (
        <>
          <p className="text-small text-muted">
            {draft.data.ai === "used"
              ? "The model on this Mac reworded some drafts."
              : "Drafted by rules from your stories; no model was used."}{" "}
            Nothing is sent: copy what you want into the form.
          </p>
          <ul className="flex flex-col gap-2">
            {draft.data.items.map((item) => (
              <Draft key={item.question} draft={item} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
