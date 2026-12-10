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

const STATUS = {
  shown: "shown",
  missing_with_evidence: "missing, you have proof",
  missing: "missing",
} as const;

function ReadBack({ view }: { view: ParserViewOut }) {
  const f = view.fields;
  const found = (value: string | null) => value ?? "not found";
  return (
    <div className="flex flex-col gap-1">
      <p className="font-semibold">
        {view.parse_score === null
          ? view.label
          : `${view.label} · ${view.parse_score} of 100 fields and order read back`}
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
        <li>Links: {f.links.join(", ") || "none"}</li>
        <li>Sections: {f.sections.join(", ") || "none"}</li>
        <li>Dates: {f.dates}</li>
      </ul>
      <details>
        <summary className="cursor-pointer font-medium">The text, in the order it is read</summary>
        <ol className="list-decimal py-2 pl-8 text-small">
          {view.lines.map((line, i) => (
            <li key={i} className="whitespace-pre-wrap">
              {line}
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}

/** CO-ATS-04: "I have this" asks the interview's three required questions; a draft story, never a resume edit. */
function IHaveThis({ skill, onDone }: { skill: string; onDone: (message: string) => void }) {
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
              ),
          },
        )
      }
      onCancel={() => onDone("")}
    />
  );
}

function Skill({ item, onHave }: { item: KeywordItem; onHave: () => void }) {
  return (
    <li aria-label={`${item.name}: ${STATUS[item.status]}`} className="flex flex-wrap gap-2">
      <span>
        <bdi>{item.name}</bdi> ({item.need}): {STATUS[item.status]}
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
  const view = useGetDocumentParserView(documentId);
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
          <ul className="flex flex-col gap-1">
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
              onDone={(message) => {
                setSkill(null);
                setSaved(message);
              }}
            />
          )}
          <output className="block">{saved}</output>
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
    </section>
  );
}

/** Off until asked: the read-back builds the Word file on the server each time. */
export function AtsCheck({ documentId }: { documentId: string }) {
  const keywords = useCheckDocumentKeywords();
  return keywords.isIdle ? (
    <div>
      <SecondaryButton onClick={() => keywords.mutate({ documentId })}>
        Check how an ATS reads it
      </SecondaryButton>
    </div>
  ) : (
    <Panel documentId={documentId} keywords={keywords} />
  );
}
