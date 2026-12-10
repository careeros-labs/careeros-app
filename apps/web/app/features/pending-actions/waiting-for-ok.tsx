import {
  ApiError,
  type PendingActionOut,
  useConfirmPendingAction,
  useListPendingActions,
  useRejectPendingAction,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { type BlockStatus, blockStatus } from "../../lib/block-status";
import { LoadError } from "../../lib/load-error";

const PROBLEMS: Record<string, string> = {
  pending_action_decided: "This was already answered. Reload to see the latest.",
  pending_action_expired: "This waited more than 24 hours, so it was dropped.",
  pending_action_invalid: "CareerOS cannot carry this out, so nothing was done.",
  pending_action_target_gone: "The job or application is no longer there, so nothing was done.",
  conflict: "The application changed since this was asked, so nothing was done.",
};

const time = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
});

/** Who asked, in plain words; the id after the colon means nothing to a person. */
export function asker(proposedBy: string): string {
  if (proposedBy === "system") return "CareerOS";
  if (proposedBy.startsWith("mcp:")) return "a connected AI app";
  if (proposedBy.startsWith("agent:")) return "a connected agent";
  return "your AI assistant";
}

export function useWaitingForOkStatus(): BlockStatus {
  const list = useListPendingActions();
  return blockStatus(list, list.data?.items.length ?? 0);
}

/** CO-AI-06: changes an assistant asked for. Nothing happens until the person says yes here. */
export function WaitingForOk() {
  const list = useListPendingActions();
  if (list.isError) {
    return (
      <LoadError
        what="What waits for your OK"
        error={list.error}
        onRetry={() => void list.refetch()}
      />
    );
  }
  const items = list.data?.items ?? [];
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="waiting-for-ok" className="flex flex-col gap-3">
      <h2 id="waiting-for-ok" className="text-h2 font-semibold">
        Waiting for your OK
      </h2>
      <p className="text-small text-muted">
        An assistant asked for these. Nothing happens unless you approve; each one is dropped after
        24 hours.
      </p>
      <ul className="flex flex-col gap-2">
        {items.map((action) => (
          <ActionCard key={action.id} action={action} />
        ))}
      </ul>
    </section>
  );
}

function ActionCard({ action }: { action: PendingActionOut }) {
  const queryClient = useQueryClient();
  // One key per card: a retry of the same Approve is done once.
  const [key] = useState(() => crypto.randomUUID());
  // Approving can save a job or move an application, so every list may change.
  const mutation = { onSettled: () => queryClient.invalidateQueries() };
  const approve = useConfirmPendingAction({
    request: { headers: { "Idempotency-Key": key } },
    mutation,
  });
  const reject = useRejectPendingAction({ mutation });
  const failed = approve.error ?? reject.error;
  const code = failed instanceof ApiError ? failed.code : "";
  const busy = approve.isPending || reject.isPending;
  return (
    <li className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-4">
      <p className="font-medium">{action.summary}</p>
      <p className="text-small text-muted">
        Asked by {asker(action.proposed_by)} · dropped {time.format(new Date(action.expires_at))}
      </p>
      {action.reason && (
        <figure className="rounded-card bg-soft p-3 text-small">
          <figcaption className="text-muted">
            Their reason, in their words (not checked):
          </figcaption>
          <blockquote>
            “<bdi>{action.reason}</bdi>”
          </blockquote>
        </figure>
      )}
      <div className="flex flex-wrap gap-2">
        <PrimaryButton busy={busy} onClick={() => approve.mutate({ actionId: action.id })}>
          Approve
        </PrimaryButton>
        <SecondaryButton busy={busy} onClick={() => reject.mutate({ actionId: action.id })}>
          Reject
        </SecondaryButton>
      </div>
      {failed && (
        <p role="alert" className="text-small text-danger">
          {PROBLEMS[code] ?? "That did not work. Try again."}
        </p>
      )}
    </li>
  );
}
