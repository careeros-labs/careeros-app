import {
  ApiError,
  type AssistantChangeOut,
  useListAssistantChanges,
  useUndoAssistantChange,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { asker } from "./waiting-for-ok";

const PROBLEMS: Record<string, string> = {
  undo_window_passed: "The 24 hours to undo this have passed.",
  conflict: "You changed this application since, so it was left as you set it.",
  application_has_history: "This job has history now, so it stays in Applications.",
  cannot_undo: "This cannot be undone here. Change it yourself on the application.",
  pending_action_decided: "This was already undone. Reload to see the latest.",
};

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

/** CO-UX-07: what an assistant changed after the person's OK, with Undo for 24 hours. */
export function AssistantChanges() {
  const list = useListAssistantChanges();
  let body;
  if (list.isPending) body = <p className="text-muted">Loading…</p>;
  else if (list.isError) {
    body = (
      <LoadError
        what="What your assistant changed"
        error={list.error}
        onRetry={() => void list.refetch()}
      />
    );
  } else if (list.data.items.length === 0) body = <p>Nothing in the last 7 days.</p>;
  else {
    body = (
      <ul className="flex w-full flex-col gap-2">
        {list.data.items.map((change) => (
          <ChangeRow key={change.id} change={change} />
        ))}
      </ul>
    );
  }
  return (
    <section aria-labelledby="assistant-changes" className="flex flex-col items-start gap-2">
      <h2 id="assistant-changes" className="text-h2 font-semibold">
        What your assistant changed
      </h2>
      <p className="text-muted">
        Changes you approved in the last 7 days. You can undo each one for 24 hours.
      </p>
      {body}
    </section>
  );
}

function ChangeRow({ change }: { change: AssistantChangeOut }) {
  const queryClient = useQueryClient();
  // One key per row: a retry of the same Undo is done once.
  const [key] = useState(() => crypto.randomUUID());
  // Undo can unsave a job or move an application, so every list may change.
  const undo = useUndoAssistantChange({
    request: { headers: { "Idempotency-Key": key } },
    mutation: { onSettled: () => queryClient.invalidateQueries() },
  });
  const code = undo.error instanceof ApiError ? undo.error.code : "";
  let state;
  if (change.status === "undone") state = <p className="text-small font-medium">Undone</p>;
  else if (change.can_undo) {
    state = (
      <div className="flex flex-wrap items-center gap-2">
        <SecondaryButton busy={undo.isPending} onClick={() => undo.mutate({ actionId: change.id })}>
          Undo
        </SecondaryButton>
        <span className="text-small text-muted">
          until {when.format(new Date(change.undo_until))}
        </span>
      </div>
    );
  } else state = <p className="text-small text-muted">Can no longer be undone</p>;
  return (
    <li className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-4">
      <p className="font-medium">{change.summary}</p>
      <p className="text-small text-muted">
        Asked by {asker(change.proposed_by)} · you approved it{" "}
        {when.format(new Date(change.decided_at))}
      </p>
      {change.reason && (
        <figure className="rounded-card bg-soft p-3 text-small">
          <figcaption className="text-muted">
            Their reason, in their words (not checked):
          </figcaption>
          <blockquote>
            “<bdi>{change.reason}</bdi>”
          </blockquote>
        </figure>
      )}
      {state}
      {undo.isError && (
        <p role="alert" className="text-small text-danger">
          {PROBLEMS[code] ?? "That did not work. Try again."}
        </p>
      )}
    </li>
  );
}
