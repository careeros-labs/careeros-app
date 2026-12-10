import {
  type BriefOut,
  type Question,
  getGetEvidenceInterviewQueryKey,
  getListEvidenceQueryKey,
  getListProjectBriefsQueryKey,
  useDeleteProjectBrief,
  useFinishProjectBrief,
  useGetEvidenceInterview,
  useListProjectBriefs,
  useUpdateProjectBrief,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useRef, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { focusAfterRemove, focusOnOpen, useAskFirst } from "../../lib/focus-later";
import { LoadError } from "../../lib/load-error";
import { serverReason } from "../../lib/server-reason";
import { Questions } from "./interview";

const STATUS: Record<BriefOut["status"], string> = {
  planned: "Planned",
  in_progress: "In progress",
  done: "Done",
};

function Brief({
  brief,
  questions,
  listHeadingId,
}: {
  brief: BriefOut;
  questions: Question[];
  listHeadingId: string;
}) {
  const headingId = useId();
  const self = useRef<HTMLElement>(null);
  const queryClient = useQueryClient();
  const reload = () => {
    void queryClient.invalidateQueries({ queryKey: getListProjectBriefsQueryKey() });
    void queryClient.invalidateQueries({ queryKey: getListEvidenceQueryKey() });
    void queryClient.invalidateQueries({ queryKey: getGetEvidenceInterviewQueryKey() });
  };
  const [finishing, setFinishing] = useState(false);
  const ask = useAskFirst();
  const remove = useDeleteProjectBrief({ mutation: { onSettled: reload } });
  const update = useUpdateProjectBrief({
    request: { headers: { "If-Match": `"${brief.version}"` } },
    mutation: { onSettled: reload },
  });
  const finish = useFinishProjectBrief({ mutation: { onSettled: reload } });
  return (
    <article
      ref={self}
      aria-labelledby={headingId}
      className="flex flex-col gap-2 rounded-2xl border border-line p-3"
    >
      <h3 id={headingId} dir="auto" className="font-semibold">
        {`${brief.skill}: ${STATUS[brief.status]}`}
      </h3>
      <p dir="auto">{brief.goal}</p>
      <ol className="list-decimal ps-6 text-small">
        {brief.steps.map((step) => (
          <li key={step} dir="auto">
            {step}
          </li>
        ))}
      </ol>
      <p className="text-small">Show at the end: {brief.show}</p>
      <p className="text-small text-muted">About {brief.hours} hours (a rough guess).</p>
      {brief.status === "done" ? (
        <p className="text-small">
          Done. Its story waits in your drafts above; it counts once you confirm it.
        </p>
      ) : (
        !finishing && (
          <div className="flex flex-wrap gap-2">
            {brief.status === "planned" && (
              <SecondaryButton
                busy={update.isPending}
                onClick={() =>
                  update.mutate({ briefId: brief.id, data: { status: "in_progress" } })
                }
              >
                I started
              </SecondaryButton>
            )}
            <SecondaryButton onClick={() => setFinishing(true)}>It is done</SecondaryButton>
          </div>
        )
      )}
      {ask.asking ? (
        <div className="flex flex-wrap gap-2">
          <SecondaryButton
            busy={remove.isPending}
            onClick={() =>
              remove.mutate(
                { briefId: brief.id },
                {
                  onSuccess: () =>
                    focusAfterRemove(self.current, document.getElementById(listHeadingId)),
                },
              )
            }
            onKeyDown={ask.keepOnEscape}
          >
            Yes, remove this plan
          </SecondaryButton>
          <SecondaryButton ref={focusOnOpen} onClick={ask.keep} onKeyDown={ask.keepOnEscape}>
            Keep it
          </SecondaryButton>
        </div>
      ) : (
        <div>
          <SecondaryButton ref={ask.askRef} onClick={ask.ask}>
            Remove plan
          </SecondaryButton>
        </div>
      )}
      {remove.isError && (
        <p role="alert" className="text-small text-danger">
          {serverReason(remove.error, "That did not work. Try again.")}
        </p>
      )}
      {update.isError && (
        <p role="alert" className="text-small text-danger">
          {serverReason(update.error, "That did not work. Try again.")}
        </p>
      )}
      {finishing && (
        <Questions
          label={`Your result for ${brief.skill}`}
          skill={brief.skill}
          questions={questions}
          pending={finish.isPending}
          error={finish.error}
          onSave={(answers) =>
            finish.mutate(
              { briefId: brief.id, data: answers },
              { onSuccess: () => setFinishing(false) },
            )
          }
          onCancel={() => setFinishing(false)}
        />
      )}
    </article>
  );
}

/** CO-ROLE-04(b), CO-PORT-03: small projects that would prove a skill you have not used yet. */
export function Briefs() {
  const id = useId();
  const briefs = useListProjectBriefs();
  const interview = useGetEvidenceInterview();

  let body;
  if (briefs.isPending) {
    body = <div aria-hidden="true" className="h-16 rounded-card bg-soft" />;
  } else if (briefs.isError) {
    body = (
      <LoadError what="Your projects" error={briefs.error} onRetry={() => void briefs.refetch()} />
    );
  } else if (briefs.data.items.length === 0) {
    body = <p>No projects yet. Pick "I have not done this" on a skill above to plan one.</p>;
  } else {
    body = (
      <div className="flex flex-col gap-3">
        {briefs.data.items.map((b) => (
          <Brief
            key={b.id}
            brief={b}
            questions={interview.data?.questions ?? []}
            listHeadingId={id}
          />
        ))}
      </div>
    );
  }
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} tabIndex={-1} className="text-h2 font-semibold">
        Small projects to prove a skill
      </h2>
      <p className="text-small text-muted">
        A plan from a fixed template, not a promise. When it is done, your result becomes a draft
        story you confirm; nothing reaches your resume without one.
      </p>
      {body}
    </section>
  );
}
