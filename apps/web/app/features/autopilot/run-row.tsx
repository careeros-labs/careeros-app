import {
  ApiError,
  type RunOut,
  getListAutopilotRunsQueryKey,
  useUpdateAutopilotRun,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { AutomaticItemCard } from "../../components/automatic-item-card";
import { PrimaryButton, SecondaryButton } from "../../components/button";
import { SafeLink } from "../../lib/safe-link";

const OPEN: RunOut["state"][] = ["queued", "needs_you", "ready_for_you", "failed"];
const WHAT: Record<RunOut["state"], string> = {
  queued: "Lined up for you",
  needs_you: "Needs you first",
  ready_for_you: "Ready for you to apply",
  submitted: "You applied",
  failed: "Could not get ready",
  skipped: "You skipped it",
};

/** One run as CO-UX-16's six fields, with the user's own moves (I applied, Skip). */
export function RunRow({ run }: { run: RunOut }) {
  const queryClient = useQueryClient();
  const [skipping, setSkipping] = useState(false);
  const [reason, setReason] = useState("");
  const update = useUpdateAutopilotRun({
    // The server only changes the version we loaded; an older one gets 409.
    request: { headers: { "If-Match": `"${run.version}"` } },
    mutation: {
      onSettled: () => queryClient.invalidateQueries({ queryKey: getListAutopilotRunsQueryKey() }),
    },
  });
  const conflict = update.error instanceof ApiError && update.error.code === "conflict";

  const open = OPEN.includes(run.state);
  return (
    <li aria-label={run.job.title}>
      <AutomaticItemCard
        what={`${WHAT[run.state]}: ${run.job.title}`}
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
                <SafeLink href={run.job.apply_url}>Open the apply link</SafeLink>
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
        undo={{ cannot: "once you mark it applied or skipped, it stays that way" }}
        actions={
          <>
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
                    className="min-h-9 rounded-full border border-line-strong bg-surface px-3"
                  />
                </label>
                <PrimaryButton type="submit" busy={update.isPending}>
                  Skip this job
                </PrimaryButton>
                <SecondaryButton onClick={() => setSkipping(false)}>Cancel</SecondaryButton>
              </form>
            )}
            {update.isError && (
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
