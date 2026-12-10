import {
  ApiError,
  type ChangeOut,
  type ChangeUpdateInStatus,
  type DocumentOut,
  approveDocument,
  getGetDocumentQueryKey,
  updateDocumentChange,
  useGetDocument,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";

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
      {change.moved_from ? (
        // A move keeps its own words: the line once, and where it goes.
        <p className="rounded-lg bg-soft p-3">
          <span className="font-semibold">{`Moves up, above line ${change.line_n}:`}</span>{" "}
          <span className="whitespace-pre-wrap break-words">{change.after}</span>
        </p>
      ) : (
        <div className="grid gap-2 md:grid-cols-2">
          <Side label="Before" text={change.before} />
          <Side label="After" text={change.after} />
        </div>
      )}
      <p>
        <span className="font-semibold">Why: </span>
        {change.reason}
      </p>
      <ul aria-label="Proof from your resume" className="flex flex-col gap-1 text-small text-muted">
        {change.proof.map((line) => (
          <li key={`${line.resume_id}-${line.line_n}`}>
            Line {line.line_n}: “{line.text}”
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

// Defined once, so React calls it only when the element first appears, not on every update.
export const focusOnArrival = (element: HTMLElement | null) => element?.focus();

/** The draft: each change before and after, why, and the resume lines that prove it. */
export function DocumentView({ documentId }: { documentId: string }) {
  const queryClient = useQueryClient();
  const queryKey = getGetDocumentQueryKey(documentId);
  const document = useGetDocument(documentId);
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
  const undecided = draft.changes.filter((c) => c.status === "proposed").length;
  return (
    <div className="flex flex-col gap-3">
      <h4 tabIndex={-1} ref={headingArrives} className="text-h2 font-semibold">
        Tailored resume draft
      </h4>
      <p>
        {editable
          ? "Nothing is sent anywhere. Accept or reject each change, then approve the draft."
          : "Approved. Nothing is sent anywhere; this copy stays in CareerOS."}
      </p>
      {draft.refused_changes > 0 && (
        <p className="text-small text-muted">
          {draft.refused_changes === 1
            ? "1 suggestion was dropped because your resume did not support it."
            : `${draft.refused_changes} suggestions were dropped because your resume did not support them.`}
        </p>
      )}
      <output className="block">{message}</output>
      <ol className="flex flex-col gap-3">
        {draft.changes.map((change, i) => (
          <ChangeCard
            key={change.id}
            change={change}
            n={i + 1}
            of={draft.changes.length}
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
