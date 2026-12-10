import {
  ApiError,
  type ChangeOut,
  type ChangeUpdateInStatus,
  type DocumentOut,
  type KeywordCheckOut,
  approveDocument,
  getGetDocumentQueryKey,
  updateDocumentChange,
  useCheckDocumentKeywords,
  useGetDocument,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { TruthTag } from "../../components/truth-tag";
import { LoadError } from "../../lib/load-error";
import { AtsCheck } from "./ats-check";

// The version the person last saw; the API refuses a change made from an older one.
const ifMatch = (document: DocumentOut) => ({ headers: { "If-Match": `"${document.version}"` } });

function Side({ label, text }: { label: string; text: string | null }) {
  return (
    <div className="rounded-lg bg-soft p-3">
      <p className="text-small font-semibold">{label}</p>
      <p className="whitespace-pre-wrap">
        {text ?? (label === "Before" ? "(new line)" : "(removed)")}
      </p>
    </div>
  );
}

function ChangeCard({
  change,
  n,
  of,
  draft,
  onStatus,
  busy,
}: {
  change: ChangeOut;
  n: number;
  of: number;
  draft: boolean;
  onStatus: (status: ChangeUpdateInStatus) => void;
  busy: boolean;
}) {
  // Pressing the chosen answer again takes it back.
  const toggle = (status: ChangeUpdateInStatus) => () =>
    onStatus(change.status === status ? "proposed" : status);
  return (
    <li
      aria-label={`Change ${n} of ${of}, line ${change.line_n}`}
      className="flex flex-col gap-2 rounded-card border border-line p-3"
    >
      <div className="grid gap-2 md:grid-cols-2">
        <Side label="Before" text={change.before} />
        <Side label="After" text={change.after} />
      </div>
      <p>
        <span className="font-semibold">Why: </span>
        {change.reason}
      </p>
      <ul aria-label="Proof from your resume" className="flex flex-col gap-1 text-small text-muted">
        {change.proof.map((line) => (
          <li
            key={`${line.resume_id}-${line.line_n}`}
            className="flex flex-wrap items-baseline gap-2"
          >
            <TruthTag kind="fact" source={`Your resume · line ${line.line_n}`} />
            <span className="break-words">“{line.text}”</span>
          </li>
        ))}
      </ul>
      {draft ? (
        <div className="flex flex-wrap gap-2">
          <SecondaryButton
            aria-pressed={change.status === "accepted"}
            busy={busy}
            onClick={toggle("accepted")}
          >
            Accept
          </SecondaryButton>
          <SecondaryButton
            aria-pressed={change.status === "rejected"}
            busy={busy}
            onClick={toggle("rejected")}
          >
            Reject
          </SecondaryButton>
        </div>
      ) : (
        <p className="text-small font-medium">
          {change.status === "accepted"
            ? "Accepted"
            : change.status === "rejected"
              ? "Rejected"
              : "Not decided"}
        </p>
      )}
    </li>
  );
}

/** What the draft left out: suggestions the check dropped, changes with no proof, and job skills
 * the person has no proof for. Never a chip: there is nothing to cite. */
function NotAdded({
  dropped,
  unproven,
  check,
}: {
  dropped: number;
  unproven: number;
  check?: KeywordCheckOut;
}) {
  const skills = check?.items.filter((i) => i.status === "missing").map((i) => i.name) ?? [];
  if (!dropped && !unproven && !skills.length) return null;
  return (
    <section aria-label="Not added" className="flex flex-col gap-1 rounded-lg bg-soft p-3">
      <p className="font-semibold">Not added</p>
      {dropped > 0 && (
        <p>
          {dropped === 1
            ? "1 suggestion was dropped because your resume did not support it."
            : `${dropped} suggestions were dropped because your resume did not support them.`}
        </p>
      )}
      {unproven > 0 && (
        <p>
          {unproven === 1
            ? "1 change had no proof in your resume."
            : `${unproven} changes had no proof in your resume.`}
        </p>
      )}
      {skills.map((name) => (
        <p key={name} className="break-words">
          {name}: the job asks for it, and you have no proof yet. Add proof in your evidence if it
          is true.
        </p>
      ))}
    </section>
  );
}

// Defined once, so React calls it only when the element first appears, not on every update.
export const focusOnArrival = (element: HTMLElement | null) => element?.focus();

/** The draft: each change before and after, why, and the resume lines that prove it. */
export function DocumentView({ documentId }: { documentId: string }) {
  const queryClient = useQueryClient();
  const queryKey = getGetDocumentQueryKey(documentId);
  const document = useGetDocument(documentId);
  // Rules only and cheap, so it runs with the draft: "Not added" and the ATS panel share it.
  const keywords = useCheckDocumentKeywords();
  const { mutate: checkKeywords } = keywords;
  useEffect(() => checkKeywords({ documentId }), [checkKeywords, documentId]);
  const [message, setMessage] = useState("");
  // Focus goes to the heading when the draft appears, and again after Approve (the button goes away).
  const heading = useRef<HTMLHeadingElement | null>(null);
  const headingArrives = useCallback((element: HTMLHeadingElement | null) => {
    heading.current = element;
    element?.focus();
  }, []);
  const settle = {
    onSuccess: (next: DocumentOut) => {
      setMessage("");
      queryClient.setQueryData(queryKey, next);
    },
    onError: (error: unknown) => {
      const stale = error instanceof ApiError && error.status === 409;
      setMessage(stale ? "This changed elsewhere; reloaded." : "Could not save. Try again.");
      if (stale) void document.refetch();
    },
  };
  const update = useMutation({
    mutationFn: ({
      draft,
      change,
      status,
    }: {
      draft: DocumentOut;
      change: string;
      status: ChangeUpdateInStatus;
    }) => updateDocumentChange(draft.id, change, { status }, ifMatch(draft)),
    ...settle,
  });
  const approve = useMutation({
    mutationFn: (draft: DocumentOut) => approveDocument(draft.id, ifMatch(draft)),
    ...settle,
    onSuccess: (next: DocumentOut) => {
      settle.onSuccess(next);
      heading.current?.focus();
    },
  });

  if (document.isPending) return <output className="block">Loading the draft…</output>;
  if (document.error instanceof ApiError && document.error.status === 404)
    return <p role="alert">Not found.</p>;
  if (!document.data)
    return (
      <LoadError what="The draft" error={document.error} onRetry={() => void document.refetch()} />
    );

  const draft = document.data;
  const editable = draft.status === "draft" && !draft.frozen;
  const busy = update.isPending || approve.isPending;
  // A change that cites nothing is never shown with a chip; it stays out (undecided is left out).
  const proven = draft.changes.filter((c) => c.proof.length > 0);
  const undecided = proven.filter((c) => c.status === "proposed").length;
  return (
    <div className="flex flex-col gap-3">
      <h4 tabIndex={-1} ref={headingArrives} className="text-h2 font-semibold">
        Tailored resume draft
      </h4>
      <p className="text-small">
        <span className="font-semibold">Draft by CareerOS AI</span>. Every change cites your own
        lines; read each one before you approve.
      </p>
      {draft.ignored_instructions && (
        // H6: the page's own words, as plain text; they were never followed.
        <p role="note" aria-label="Ignored instructions" className="break-words text-small">
          This job page tried to give instructions to AI. Ignored: “
          <bdi>{draft.ignored_instructions}</bdi>”
        </p>
      )}
      <p>
        {editable
          ? "Nothing is sent anywhere. Accept or reject each change, then approve the draft."
          : "Approved. Nothing is sent anywhere; this copy stays in CareerOS."}
      </p>
      <output className="block">{message}</output>
      <ol className="flex flex-col gap-3">
        {proven.map((change, i) => (
          <ChangeCard
            key={change.id}
            change={change}
            n={i + 1}
            of={proven.length}
            draft={editable}
            busy={busy}
            onStatus={(next) => update.mutate({ draft, change: change.id, status: next })}
          />
        ))}
      </ol>
      {editable && (
        <div className="flex flex-wrap items-center gap-3">
          <PrimaryButton busy={busy} onClick={() => approve.mutate(draft)}>
            Approve this draft
          </PrimaryButton>
          {undecided > 0 && <p>{undecided} not decided will be left out.</p>}
        </div>
      )}
      <NotAdded
        dropped={draft.refused_changes}
        unproven={draft.changes.length - proven.length}
        check={keywords.data}
      />
      <AtsCheck documentId={draft.id} keywords={keywords} />
      <details>
        <summary className="cursor-pointer font-medium">
          The whole text with accepted changes
        </summary>
        <ol className="list-decimal py-2 pl-8 text-small">
          {draft.lines.map((line) => (
            <li key={line.n} value={line.n} className="whitespace-pre-wrap">
              {line.text}
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}
