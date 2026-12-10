import {
  ApiError,
  type RunOut,
  getListAutopilotRunsQueryKey,
  useUndoAutopilotSkip,
  useUpdateAutopilotRun,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { AutomaticItemCard, type UndoInfo } from "../../components/automatic-item-card";
import { PrimaryButton, SecondaryButton } from "../../components/button";
import { SafeLink } from "../../lib/safe-link";
import { RunReview } from "./run-review";

const OPEN: RunOut["state"][] = ["queued", "needs_you", "ready_for_you", "failed"];
const WHAT: Record<RunOut["state"], string> = {
  queued: "Lined up for you",
  needs_you: "Needs you first",
  ready_for_you: "Ready for you to apply",
  submitted: "You applied",
  failed: "Could not get ready",
  skipped: "You skipped it",
};
const day = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" });

/** One run as CO-UX-16's six fields, with the user's own moves (I applied, Skip). */
export function RunRow({ run }: { run: RunOut }) {
  const queryClient = useQueryClient();
  const [skipping, setSkipping] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  // The server only changes the version we loaded; an older one gets 409.
  const loaded = { headers: { "If-Match": `"${run.version}"` } };
  const reload = () => queryClient.invalidateQueries({ queryKey: getListAutopilotRunsQueryKey() });
  const update = useUpdateAutopilotRun({ request: loaded, mutation: { onSettled: reload } });
  const undo = useUndoAutopilotSkip({
    request: loaded,
    mutation: { onSuccess: () => setMessage("Back in your list."), onSettled: reload },
  });
  const failed = update.error ?? undo.error;
  const conflict = failed instanceof ApiError && failed.code === "conflict";

  const open = OPEN.includes(run.state);
  // Said before the choice (CO-UX-16): "I applied" stays; a skip of yours can be put back.
  const undoField: UndoInfo = run.undoable
    ? {
        onUndo: () => undo.mutate({ runId: run.id }),
        text: "Undo skip",
        name: `Undo skip of ${run.job.title}`,
        busy: undo.isPending,
      }
    : {
        cannot:
          run.state === "submitted"
            ? "you marked it applied"
            : run.state === "skipped"
              ? "this skip cannot be put back; the reason is above"
              : "marking it applied stays; a skip you can undo later",
      };
  return (
    <li aria-label={run.job.title}>
      <AutomaticItemCard
        // Only a skip that can be put back is surely the person's own (undoable needs skipped_from).
        what={`${run.state === "skipped" && !run.undoable ? "Skipped" : WHAT[run.state]}: ${run.job.title}`}
        why={run.reason}
        source={
          <>
            <Link to={`/jobs/${run.job.id}`} className="font-medium text-primary underline">
              Open the job
            </Link>{" "}
            at <bdi>{run.job.company_name ?? "a company not named"}</bdi>
            {run.job.apply_url && (
              <>
                {" · "}
                <SafeLink href={run.job.apply_url}>Open to apply myself</SafeLink>
                <span className="text-muted"> We never submit for you.</span>
              </>
            )}
          </>
        }
        // shortcut: RunOut has no confidence from code checks yet (CO-UX-15), so it says so.
        certainty={{ kind: "unknown" }}
        ifNothing={
          open
            ? "Nothing is sent: CareerOS never applies for you. It stays here until you apply or skip it."
            : "Nothing changes."
        }
        undo={undoField}
        actions={
          <>
            {run.state === "submitted" && (
              <p className="text-small">
                You marked this applied on {day.format(new Date(run.updated_at))}.
              </p>
            )}
            {open && (
              <div>
                <button
                  type="button"
                  aria-expanded={reviewing}
                  onClick={() => setReviewing(!reviewing)}
                  className="text-small font-medium underline"
                >
                  Review what we prepared
                </button>
              </div>
            )}
            {reviewing && open && <RunReview runId={run.id} />}
            <output className="text-small">{message}</output>
            {open && !skipping && (
              <div className="flex flex-wrap gap-2">
                <PrimaryButton
                  aria-label={`I applied to ${run.job.title}`}
                  busy={update.isPending}
                  onClick={() => update.mutate({ runId: run.id, data: { state: "submitted" } })}
                >
                  I applied
                </PrimaryButton>
                <SecondaryButton
                  aria-label={`Skip ${run.job.title}`}
                  onClick={() => setSkipping(true)}
                >
                  Skip
                </SecondaryButton>
              </div>
            )}
            {skipping && (
              <form
                className="flex flex-wrap items-end gap-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  const data = reason.trim()
                    ? { state: "skipped" as const, reason: reason.trim() }
                    : { state: "skipped" as const };
                  update.mutate({ runId: run.id, data });
                }}
              >
                <label className="flex flex-col gap-1">
                  <span className="text-small font-medium">Why skip? (optional)</span>
                  <input
                    value={reason}
                    maxLength={200}
                    onChange={(event) => setReason(event.target.value)}
                    className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
                  />
                </label>
                <PrimaryButton type="submit" busy={update.isPending}>
                  Skip this job
                </PrimaryButton>
                <SecondaryButton onClick={() => setSkipping(false)}>Cancel</SecondaryButton>
              </form>
            )}
            {(update.isError || undo.isError) && (
              <p role="alert" className="text-small text-danger">
                {conflict
                  ? "This changed in another tab or device. Reload to see the latest."
                  : "Could not save that. Try again."}
              </p>
            )}
          </>
        }
      />
    </li>
  );
}
