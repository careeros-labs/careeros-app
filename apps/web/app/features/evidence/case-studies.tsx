import {
  type CaseStudyOut,
  type EvidenceOut,
  getListCaseStudiesQueryKey,
  useCreateCaseStudy,
  useDeleteCaseStudy,
  useListCaseStudies,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { focusAfterRemove, focusOnOpen, useAskFirst } from "../../lib/focus-later";
import { serverReason } from "../../lib/server-reason";
import { explanations } from "./explanations";

function useReload() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: getListCaseStudiesQueryKey() });
}

const PARTS: [keyof CaseStudyOut, string][] = [
  ["problem", "Problem"],
  ["approach", "Approach"],
  ["built", "What I built"],
  ["result", "Result"],
  ["learned", "What I learned"],
];

const SPOKEN = [
  ["short", "30 seconds"],
  ["medium", "1 minute"],
  ["long", "2 minutes"],
] as const;

/** H9: the same story said in 30 seconds, 1 minute and 2 minutes; copied, never sent. */
function SayItOutLoud({ study }: { study: CaseStudyOut }) {
  const versions = explanations(study);
  const [copied, setCopied] = useState<string | null>(null);
  return (
    <ul aria-label="Say it out loud" className="flex flex-col gap-2 text-small">
      {SPOKEN.map(([size, label]) =>
        versions[size] ? (
          <li key={size} className="flex flex-col gap-1">
            <span>
              <span className="font-medium">{label}:</span> <bdi>{versions[size]}</bdi>
            </span>
            <span className="flex items-center gap-2">
              <SecondaryButton
                aria-label={`Copy the ${label} version`}
                onClick={() =>
                  navigator.clipboard.writeText(versions[size]).then(
                    () => setCopied(size),
                    () => setCopied(null),
                  )
                }
              >
                Copy
              </SecondaryButton>
              {copied === size && <output>Copied.</output>}
            </span>
          </li>
        ) : null,
      )}
    </ul>
  );
}

function Study({ study, listHeadingId }: { study: CaseStudyOut; listHeadingId: string }) {
  const id = useId();
  const self = useRef<HTMLElement>(null);
  const reload = useReload();
  const ask = useAskFirst();
  const remove = useDeleteCaseStudy({ mutation: { onSettled: reload } });
  return (
    <article
      ref={self}
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-3"
    >
      <h3 id={id} className="font-semibold">
        <bdi>{study.title}</bdi>
      </h3>
      {PARTS.map(([key, label]) =>
        study[key] ? (
          <p key={key} dir="auto" className="whitespace-pre-line text-small">
            {label}: {String(study[key])}
          </p>
        ) : null,
      )}
      {study.sources_missing ? (
        <p className="text-small font-medium text-danger">
          {study.sources_missing === 1
            ? "1 story it was built from was deleted or is no longer confirmed."
            : `${study.sources_missing} stories it was built from were deleted or are no longer confirmed.`}{" "}
          Check this case study.
        </p>
      ) : null}
      <SayItOutLoud study={study} />
      {study.skills?.length ? (
        <p className="text-small text-muted">{study.skills.join(", ")}</p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {ask.asking ? (
          <>
            <SecondaryButton
              busy={remove.isPending}
              onClick={() =>
                remove.mutate(
                  { caseStudyId: study.id },
                  {
                    onSuccess: () =>
                      focusAfterRemove(self.current, document.getElementById(listHeadingId)),
                  },
                )
              }
              onKeyDown={ask.keepOnEscape}
            >
              Yes, delete
            </SecondaryButton>
            <SecondaryButton ref={focusOnOpen} onClick={ask.keep} onKeyDown={ask.keepOnEscape}>
              Keep it
            </SecondaryButton>
          </>
        ) : (
          <SecondaryButton ref={ask.askRef} onClick={ask.ask}>
            Delete
          </SecondaryButton>
        )}
      </div>
      {remove.isError && (
        <p role="alert" className="text-small text-danger">
          {serverReason(remove.error, "That did not work. Try again.")}
        </p>
      )}
    </article>
  );
}

function MakeStudy({ stories }: { stories: EvidenceOut[] }) {
  const reload = useReload();
  const create = useCreateCaseStudy({ mutation: { onSettled: reload } });
  const [title, setTitle] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [problem, setProblem] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!title.trim() || picked.length === 0) {
      return setProblem("Give it a title and tick at least one story.");
    }
    setProblem("");
    create.mutate(
      { data: { title: title.trim(), evidence_ids: picked } },
      {
        onSuccess: () => {
          setTitle("");
          setPicked([]);
        },
      },
    );
  }

  return (
    <form
      aria-label="Make a case study"
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-2xl bg-soft p-4"
    >
      <label className="flex flex-col gap-1">
        Title
        <input
          value={title}
          maxLength={200}
          onChange={(e) => setTitle(e.target.value)}
          className="rounded-2xl border border-line-strong bg-surface p-2"
        />
      </label>
      <fieldset className="flex flex-col gap-1">
        <legend className="mb-1">Built from these confirmed stories</legend>
        {stories.map((story) => (
          <label key={story.id} className="flex items-start gap-2">
            <input
              type="checkbox"
              checked={picked.includes(story.id)}
              onChange={(e) =>
                setPicked((now) =>
                  e.target.checked ? [...now, story.id] : now.filter((x) => x !== story.id),
                )
              }
              className="mt-1 size-4"
            />
            <bdi>{story.action ?? story.built}</bdi>
          </label>
        ))}
      </fieldset>
      <div>
        <PrimaryButton type="submit" busy={create.isPending}>
          Make case study
        </PrimaryButton>
      </div>
      <p role="alert" className="text-danger">
        {problem ||
          (create.isError ? serverReason(create.error, "The case study could not be made.") : "")}
      </p>
    </form>
  );
}

/** Case studies built from confirmed stories (CO-PORT-01), and a JSON download of them. */
export function CaseStudies({ stories }: { stories: EvidenceOut[] }) {
  const id = useId();
  const studies = useListCaseStudies();
  const items = studies.data?.items ?? [];
  const json = JSON.stringify(items, null, 2);
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} tabIndex={-1} className="text-h2 font-semibold">
        Case studies
      </h2>
      {studies.isError && <p role="alert">The case studies could not be loaded.</p>}
      {items.length === 0 ? (
        <p>No case studies yet. Make one from your confirmed stories.</p>
      ) : (
        <>
          {items.map((study) => (
            <Study key={study.id} study={study} listHeadingId={id} />
          ))}
          <p>
            {/* A data link: the browser saves the file; nothing is sent anywhere. */}
            <a
              href={`data:application/json;charset=utf-8,${encodeURIComponent(json)}`}
              download="case-studies.json"
              className="font-medium text-primary underline"
            >
              Download case studies as JSON
            </a>
          </p>
        </>
      )}
      {stories.length > 0 ? (
        <MakeStudy stories={stories} />
      ) : (
        <p className="text-small text-muted">Confirm a story first; case studies use only those.</p>
      )}
    </section>
  );
}
