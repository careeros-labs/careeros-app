import {
  type BriefDoneIn,
  type Question,
  getGetEvidenceInterviewQueryKey,
  getListEvidenceQueryKey,
  getListProjectBriefsQueryKey,
  useAnswerEvidenceInterview,
  useCreateProjectBrief,
  useGetEvidenceInterview,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { serverReason } from "../../lib/server-reason";

const box = "rounded-2xl border border-line-strong bg-surface p-2";

/** The interview's questions about one skill; also asked when a project brief is done. */
export function Questions({
  label,
  skill,
  questions,
  pending,
  error,
  onSave,
  onCancel,
  children,
}: {
  label: string;
  skill: string;
  questions: Question[];
  pending: boolean;
  error: unknown;
  onSave: (answers: BriefDoneIn) => void;
  onCancel: () => void;
  children?: ReactNode;
}) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = Object.fromEntries(
      questions.map((q) => [q.key, (answers[q.key] ?? "").trim()] as const).filter(([, a]) => a),
    );
    if (questions.some((q) => q.required && !trimmed[q.key])) {
      return setProblem("Answer the three questions that are not marked optional.");
    }
    setProblem("");
    onSave(trimmed as unknown as BriefDoneIn); // the three required ones are there
  }

  return (
    <form
      aria-label={label}
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-2xl bg-soft p-4"
    >
      {questions.map((q) => (
        <label key={q.key} className="flex flex-col gap-1">
          {q.text.replace("{skill}", skill)}
          {!q.required && " (optional)"}
          <textarea
            value={answers[q.key] ?? ""}
            rows={2}
            maxLength={2000}
            onChange={(e) => setAnswers({ ...answers, [q.key]: e.target.value })}
            className={box}
          />
        </label>
      ))}
      <div className="flex flex-wrap gap-2">
        <PrimaryButton type="submit" disabled={pending}>
          Save as a draft
        </PrimaryButton>
        <SecondaryButton onClick={onCancel}>Not now</SecondaryButton>
        {children}
      </div>
      <p role="alert" className="text-danger">
        {problem || (error ? serverReason(error, "Your answers were not saved. Try again.") : "")}
      </p>
    </form>
  );
}

function AskAbout({
  skill,
  questions,
  onDone,
}: {
  skill: string;
  questions: Question[];
  onDone: (message: string) => void;
}) {
  const queryClient = useQueryClient();
  const reload = (key: readonly unknown[]) => void queryClient.invalidateQueries({ queryKey: key });
  const answer = useAnswerEvidenceInterview({
    mutation: {
      onSettled: () => {
        reload(getListEvidenceQueryKey());
        reload(getGetEvidenceInterviewQueryKey());
      },
    },
  });
  const plan = useCreateProjectBrief({
    mutation: { onSettled: () => reload(getListProjectBriefsQueryKey()) },
  });
  return (
    <Questions
      label={`Questions about ${skill}`}
      skill={skill}
      questions={questions}
      pending={answer.isPending || plan.isPending}
      error={answer.error ?? plan.error}
      onSave={(answers) =>
        answer.mutate(
          { data: { skill, ...answers } },
          {
            onSuccess: () =>
              onDone(`Saved a draft about ${skill}. Confirm it above when it reads right.`),
          },
        )
      }
      onCancel={() => onDone("")}
    >
      <SecondaryButton
        disabled={plan.isPending}
        onClick={() =>
          plan.mutate(
            { data: { skill } },
            { onSuccess: () => onDone(`Planned a small project for ${skill}; see it below.`) },
          )
        }
      >
        I have not done this: plan a small project
      </SecondaryButton>
    </Questions>
  );
}

/** CO-EVD-04: a few questions turn a skill your jobs ask for into a draft story you confirm. */
export function Interview() {
  const id = useId();
  const interview = useGetEvidenceInterview();
  const [skill, setSkill] = useState<string | null>(null);
  const [saved, setSaved] = useState("");

  let body;
  if (interview.isPending) {
    body = <div aria-hidden="true" className="h-16 rounded-card bg-soft" />;
  } else if (interview.isError) {
    body = (
      <LoadError
        what="Skills to prove"
        error={interview.error}
        onRetry={() => void interview.refetch()}
      />
    );
  } else if (interview.data.skills.length === 0) {
    body = <p>Your matching jobs ask for no skill that lacks a confirmed story.</p>;
  } else {
    body = (
      <>
        <ul className="flex flex-col gap-2">
          {interview.data.skills.map((s) => (
            <li key={s.skill} className="flex flex-wrap items-center gap-3">
              <span>
                <bdi>{s.skill}</bdi>: {s.jobs} matching {s.jobs === 1 ? "job names" : "jobs name"}{" "}
                it, proof now {s.level}.
              </span>
              <SecondaryButton
                aria-label={`Answer questions about ${s.skill}`}
                onClick={() => {
                  setSaved("");
                  setSkill(s.skill);
                }}
              >
                Answer questions
              </SecondaryButton>
            </li>
          ))}
        </ul>
        {skill && (
          <AskAbout
            key={skill}
            skill={skill}
            questions={interview.data.questions}
            onDone={(message) => {
              setSkill(null);
              setSaved(message);
            }}
          />
        )}
      </>
    );
  }
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-h2 font-semibold">
        Prove a skill your jobs ask for
      </h2>
      <p className="text-small text-muted">
        Three short questions. Your answers become a draft; it counts once you confirm it.
      </p>
      {body}
      <output className="text-small">{saved}</output>
    </section>
  );
}
