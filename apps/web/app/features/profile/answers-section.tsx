import {
  type AnswerOut,
  getListAnswersQueryKey,
  useDeleteAnswer,
  useListAnswers,
  usePutAnswer,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import {
  ANSWER_KEYS,
  ANSWER_NOTES,
  type AnswerDraft,
  answerText,
  checkAnswer,
  draftKey,
  passedDate,
  questionOf,
} from "./answers";
import { FIX_MESSAGE, fieldErrors } from "./preferences";

const CONSENT = "I typed this answer myself. Store it so the extension can fill this question.";
const input = "min-h-11 rounded-full border border-line-strong bg-surface px-3 font-normal";
const EMPTY: AnswerDraft = { key: "", skill: "", value: "", consent: false };

/** A label around its control, with the error under it read out by screen readers. */
function Field({
  label,
  error,
  children,
}: {
  label: string;
  error?: string;
  children: (describedBy: string | undefined) => ReactNode;
}) {
  const errorId = useId();
  return (
    <div className="flex flex-col gap-1">
      <label className="flex flex-col gap-1 font-medium">
        {label}
        {children(error ? errorId : undefined)}
      </label>
      {error && (
        <p id={errorId} className="text-small text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

type FormProps = {
  profileId: string;
  saved?: AnswerOut; // editing this one; otherwise a new answer
  onSaved: (question: string) => void;
  onCancel?: () => void;
};

function AnswerForm({ profileId, saved, onSaved, onCancel }: FormProps) {
  const queryClient = useQueryClient();
  const put = usePutAnswer();
  const [draft, setDraft] = useState<AnswerDraft>(() =>
    saved
      ? {
          ...EMPTY,
          key: saved.key,
          value:
            typeof saved.answer === "boolean"
              ? saved.answer
                ? "yes"
                : "no"
              : String(saved.answer),
        }
      : EMPTY,
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [status, setStatus] = useState("");
  const errorId = useId();
  const change = (part: Partial<AnswerDraft>) => setDraft((current) => ({ ...current, ...part }));

  const chosen = saved
    ? {
        key: saved.key,
        info: { question: questionOf(saved.key), kind: saved.kind, legal: saved.legal },
      }
    : draftKey(draft);
  const question = chosen?.info.question ?? "";

  async function submit() {
    setStatus("");
    const { answer, errors: found } = checkAnswer(
      draft,
      chosen?.info.kind ?? "text",
      chosen?.info.legal ?? false,
    );
    if (!chosen || answer === undefined) {
      setErrors(found);
      setStatus(FIX_MESSAGE);
      return;
    }
    try {
      await put.mutateAsync({
        profileId,
        key: chosen.key,
        data: { answer, consent: chosen.info.legal && draft.consent },
      });
      await queryClient.invalidateQueries({ queryKey: getListAnswersQueryKey(profileId) });
      setErrors({});
      if (!saved) setDraft(EMPTY);
      onSaved(questionOf(chosen.key));
    } catch (error) {
      const sent = fieldErrors(error, {}, ANSWER_NOTES);
      setErrors(sent);
      setStatus(Object.keys(sent).length > 0 ? FIX_MESSAGE : "Could not save. Try again.");
    }
  }

  let answerField = null;
  if (chosen?.info.kind === "yes_no") {
    answerField = (
      <fieldset
        aria-describedby={errors.answer ? errorId : undefined}
        className="flex flex-col gap-2"
      >
        <legend className="mb-1 font-medium">{question}</legend>
        <div className="flex gap-4">
          {(["yes", "no"] as const).map((choice) => (
            <label key={choice} className="inline-flex items-center gap-2">
              <input
                type="radio"
                name={`answer-${errorId}`}
                checked={draft.value === choice}
                onChange={() => change({ value: choice })}
                className="size-4"
              />
              {choice === "yes" ? "Yes" : "No"}
            </label>
          ))}
        </div>
        {errors.answer && (
          <p id={errorId} className="text-small text-danger">
            {errors.answer}
          </p>
        )}
      </fieldset>
    );
  } else if (chosen) {
    const number = chosen.info.kind === "number";
    answerField = (
      <Field label={question} error={errors.answer}>
        {(describedBy) => (
          <input
            type="text"
            inputMode={number ? "decimal" : undefined}
            maxLength={number ? 5 : 2000}
            aria-invalid={errors.answer ? true : undefined}
            aria-describedby={describedBy}
            value={draft.value}
            onChange={(event) => change({ value: event.target.value })}
            className={number ? `${input} w-24` : input}
          />
        )}
      </Field>
    );
  }

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      className="flex max-w-3xl flex-col gap-4"
    >
      {!saved && (
        <Field label="Question" error={errors.key}>
          {(describedBy) => (
            <select
              value={draft.key}
              aria-describedby={describedBy}
              onChange={(event) => setDraft({ ...EMPTY, key: event.target.value })}
              className={`${input} w-fit`}
            >
              <option value="">Choose a question</option>
              {Object.entries(ANSWER_KEYS).map(([key, info]) => (
                <option key={key} value={key}>
                  {info.legal ? `${info.question} (legal)` : info.question}
                </option>
              ))}
              <option value="years">Years with a skill…</option>
            </select>
          )}
        </Field>
      )}
      {draft.key === "years" && (
        <Field label="Skill" error={errors.skill}>
          {(describedBy) => (
            <input
              type="text"
              aria-invalid={errors.skill ? true : undefined}
              aria-describedby={describedBy}
              value={draft.skill}
              onChange={(event) => change({ skill: event.target.value })}
              className={input}
            />
          )}
        </Field>
      )}
      {answerField}
      {chosen?.info.legal && (
        <Checkbox
          label={CONSENT}
          checked={draft.consent}
          error={errors.consent}
          onChange={(consent) => change({ consent })}
        />
      )}
      <div className="flex flex-wrap items-center gap-3">
        <PrimaryButton
          type="submit"
          busy={put.isPending}
          aria-label={saved ? `Save answer: ${question}` : undefined}
        >
          {put.isPending ? "Saving…" : saved ? "Save" : "Save answer"}
        </PrimaryButton>
        {onCancel && <SecondaryButton onClick={onCancel}>Cancel</SecondaryButton>}
        <output>{status}</output>
      </div>
    </form>
  );
}

function AnswerRow({
  profileId,
  saved,
  onEdit,
  onDeleted,
}: {
  profileId: string;
  saved: AnswerOut;
  onEdit: () => void;
  onDeleted: (text: string) => void;
}) {
  const queryClient = useQueryClient();
  // A learned answer has no fixed question; show the words it was typed for.
  const question =
    saved.key.startsWith("q_") && saved.question_text_example
      ? saved.question_text_example
      : questionOf(saved.key);
  const old = saved.key.startsWith("q_") ? passedDate(saved.answer) : null;
  const remove = useDeleteAnswer({
    mutation: {
      onSuccess: () => onDeleted(`Deleted your answer to "${question}".`),
      onError: () => onDeleted("Could not delete. Try again."),
      onSettled: () =>
        queryClient.invalidateQueries({ queryKey: getListAnswersQueryKey(profileId) }),
    },
  });
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{question}</span>
        {saved.legal && (
          <span className="rounded-full border border-line-strong px-2 text-small font-medium">
            Legal
          </span>
        )}
      </div>
      <p>{answerText(saved)}</p>
      {old && (
        <p className="text-small text-danger">
          This answer names a date that has passed: {old}. Check it before you use it again.
        </p>
      )}
      {saved.question_text_example && (
        <p className="text-small text-muted">Asked as: {saved.question_text_example}</p>
      )}
      <div className="flex flex-wrap gap-2">
        <SecondaryButton aria-label={`Edit answer: ${question}`} onClick={onEdit}>
          Edit
        </SecondaryButton>
        <SecondaryButton
          aria-label={`Delete answer: ${question}`}
          busy={remove.isPending}
          onClick={() => {
            if (window.confirm(`Delete your answer to "${question}"? Earlier versions go too.`))
              remove.mutate({ profileId, key: saved.key });
          }}
        >
          Delete
        </SecondaryButton>
      </div>
    </>
  );
}

/** The person's own answers to common form questions, which the extension fills on job forms. */
export function AnswersSection({ profileId }: { profileId: string }) {
  const answers = useListAnswers(profileId);
  const [editing, setEditing] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const saved = (question: string) => {
    setEditing(null);
    setStatus(`Saved your answer to "${question}".`);
  };

  let list;
  if (answers.isPending) list = <p className="text-muted">Loading answers…</p>;
  else if (answers.isError) {
    list = (
      <p role="alert">
        Your answers could not be loaded.{" "}
        <button type="button" onClick={() => void answers.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (answers.data.items.length === 0)
    list = <p className="text-muted">No saved answers yet.</p>;
  else {
    list = (
      <ul className="flex max-w-3xl flex-col gap-3">
        {answers.data.items.map((item) => (
          <li key={item.key} className="flex flex-col gap-2 rounded-2xl border border-line p-3">
            {editing === item.key ? (
              <AnswerForm
                profileId={profileId}
                saved={item}
                onSaved={saved}
                onCancel={() => setEditing(null)}
              />
            ) : (
              <AnswerRow
                profileId={profileId}
                saved={item}
                onEdit={() => setEditing(item.key)}
                onDeleted={setStatus}
              />
            )}
          </li>
        ))}
      </ul>
    );
  }

  return (
    <>
      <p className="max-w-3xl text-muted">
        Legal and work-status answers are never guessed. The extension fills them only with what you
        save here, and only when the form asks in the usual words. A question with &quot;not&quot;
        in it, like &quot;Are you NOT a US citizen?&quot;, is never filled automatically: you answer
        it yourself.
      </p>
      {list}
      <output className="block">{status}</output>
      <h3 className="font-semibold">Add an answer</h3>
      <AnswerForm profileId={profileId} onSaved={saved} />
    </>
  );
}
