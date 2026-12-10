import {
  type KeywordItem,
  type ParserViewOut,
  getGetEvidenceInterviewQueryKey,
  getListEvidenceQueryKey,
  useAnswerEvidenceInterview,
  useCheckDocumentKeywords,
  useGetDocumentParserView,
  useGetEvidenceInterview,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { Questions } from "../evidence/interview";

// Defined once (not inline), so React focuses the heading only when it first appears.
const focusOnArrival = (element: HTMLElement | null) => element?.focus();

const NEED = { must: "must-have", listed: "asked for", nice: "nice to have" } as const;

// "mentioned" proof has no confirmed story (the skills list or a draft): never call it proof.
function status(item: KeywordItem) {
  if (item.status !== "missing_with_evidence") return item.status;
  return item.stories ? "missing, you have proof" : "missing, not confirmed yet";
}

function ReadBack({ view }: { view: ParserViewOut }) {
  const f = view.fields;
  const found = (value: string | null) => value ?? "not found";
  return (
    <div className="flex flex-col gap-1">
      <p className="font-semibold">
        {view.parse_score === null
          ? view.label
          : `${view.label} · read-back score ${view.parse_score} of 100 (fields and order)`}
      </p>
      <p>
        {view.columns === 1 ? "1 column" : `${view.columns} columns`}, {view.unreadable_lines}{" "}
        {view.unreadable_lines === 1 ? "line" : "lines"} unreadable
      </p>
      {view.over_size_limit && <p>Over 2.5 MB: some systems cannot read a file this big.</p>}
      <ul className="text-small">
        <li>Name: {found(f.name)}</li>
        <li>Email: {found(f.email)}</li>
        <li>Phone: {found(f.phone)}</li>
        <li className="break-words">Links: {f.links.join(", ") || "none"}</li>
        <li>Sections: {f.sections.join(", ") || "none"}</li>
        <li>Dates: {f.dates}</li>
      </ul>
      <details>
        <summary className="cursor-pointer font-medium">The text, in the order it is read</summary>
        <ol className="list-decimal py-2 pl-8 text-small">
          {view.lines.map((line, i) => (
            <li key={i} className="break-words whitespace-pre-wrap">
              {line}
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}

/** CO-ATS-04: "I have this" asks the interview's three required questions; a draft story, never a resume edit. */
function IHaveThis({
  skill,
  onDone,
}: {
  skill: string;
  onDone: (message: string, saved: boolean) => void;
}) {
  const queryClient = useQueryClient();
  const interview = useGetEvidenceInterview();
  const answer = useAnswerEvidenceInterview({
    mutation: {
      onSettled: () => {
        void queryClient.invalidateQueries({ queryKey: getListEvidenceQueryKey() });
        void queryClient.invalidateQueries({ queryKey: getGetEvidenceInterviewQueryKey() });
      },
    },
  });
  if (interview.isPending) return <output className="block">Loading the questions…</output>;
  if (interview.isError)
    return (
      <LoadError
        what="The questions"
        error={interview.error}
        onRetry={() => void interview.refetch()}
      />
    );
  return (
    <Questions
      label={`Questions about ${skill}`}
      skill={skill}
      questions={interview.data.questions.filter((q) => q.required)}
      pending={answer.isPending}
      error={answer.error}
      onSave={(answers) =>
        answer.mutate(
          { data: { skill, ...answers } },
          {
            onSuccess: () =>
              onDone(
                `Saved a draft story about ${skill}. Confirm it in your evidence, then tailor again. Your resume is not changed.`,
                true,
              ),
          },
        )
      }
      onCancel={() => onDone("", false)}
    />
  );
}

function Skill({ item, onHave }: { item: KeywordItem; onHave: () => void }) {
  return (
    <li className="flex flex-wrap gap-2">
      <span className="break-words">
        <bdi>{item.name}</bdi> ({NEED[item.need]}): {status(item)}
      </span>
      {item.status === "missing" && (
        <SecondaryButton aria-label={`I have this: ${item.name}`} onClick={onHave}>
          I have this
        </SecondaryButton>
      )}
    </li>
  );
}

/** CO-ATS-01..04: what a parser reads from the exported file and which job skills it shows. */
function Panel({
  documentId,
  keywords,
}: {
  documentId: string;
  keywords: ReturnType<typeof useCheckDocumentKeywords>;
}) {
  const id = useId();
  // Each read builds the Word file on the server: never on window focus, one retry at most.
  const view = useGetDocumentParserView(documentId, undefined, {
    query: { refetchOnWindowFocus: false, retry: 1 },
  });
  const [skill, setSkill] = useState<string | null>(null);
  const [saved, setSaved] = useState("");
  const check = keywords.data;
  return (
    <section
      aria-labelledby={id}
      className="flex flex-col gap-3 rounded-card border border-line p-3"
    >
      <h5 id={id} tabIndex={-1} ref={focusOnArrival} className="font-semibold">
        What an ATS reads
      </h5>
      {view.isPending ? (
        <output className="block">Reading the file…</output>
      ) : view.isError ? (
        <LoadError what="The read-back" error={view.error} onRetry={() => void view.refetch()} />
      ) : (
        <ReadBack view={view.data} />
      )}
      {keywords.isPending ? (
        <output className="block">Checking the job's skills…</output>
      ) : !check ? (
        <LoadError
          what="The skills check"
          error={keywords.error}
          onRetry={() => keywords.mutate({ documentId })}
        />
      ) : (
        <div className="flex flex-col gap-2">
          <p className="font-semibold">{check.label}</p>
          <ul aria-label="Job skills" className="flex flex-col gap-1">
            {check.items.map((item) => (
              <Skill
                key={item.name}
                item={item}
                onHave={() => {
                  setSaved("");
                  setSkill(item.name);
                }}
              />
            ))}
          </ul>
          {skill && (
            <IHaveThis
              key={skill}
              skill={skill}
              onDone={(message, stored) => {
                setSkill(null);
                setSaved(message);
                // The new draft makes the skill "not confirmed yet": no second "I have this".
                if (stored) keywords.mutate({ documentId });
              }}
            />
          )}
          {check.fixes.length > 0 && (
            <ul className="list-disc pl-6 text-small">
              {check.fixes.map((fix) => (
                <li key={fix}>{fix}</li>
              ))}
            </ul>
          )}
          <p className="text-small text-muted">{check.note}</p>
        </div>
      )}
      <output className="block">{saved}</output>
      {!view.isPending && !keywords.isPending && (
        <div>
          <SecondaryButton
            onClick={() => {
              setSaved("");
              void view.refetch();
              keywords.mutate({ documentId });
            }}
          >
            Check again
          </SecondaryButton>
        </div>
      )}
    </section>
  );
}

/** Off until asked: the read-back builds the Word file on the server each time. */
export function AtsCheck({
  documentId,
  keywords,
}: {
  documentId: string;
  keywords: ReturnType<typeof useCheckDocumentKeywords>;
}) {
  const [open, setOpen] = useState(false);
  return !open ? (
    <div>
      <SecondaryButton onClick={() => setOpen(true)}>Check how an ATS reads it</SecondaryButton>
    </div>
  ) : (
    <Panel documentId={documentId} keywords={keywords} />
  );
}
