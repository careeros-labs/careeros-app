import {
  ApiError,
  type RunOut,
  getListAutopilotRunsQueryKey,
  useUpdateAutopilotRun,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { SafeLink } from "../../lib/safe-link";

const OPEN: RunOut["state"][] = ["queued", "needs_you", "ready_for_you", "failed"];

/** One run: the job, why it is here, and the user's own moves (I applied, Skip). */
export function RunRow({ run }: { run: RunOut }) {
  const titleId = useId();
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

  return (
    <li
      aria-labelledby={titleId}
      className="flex flex-col gap-2 rounded-card border border-line p-4"
    >
      <div className="flex flex-wrap items-baseline gap-x-3">
        <h3 id={titleId} className="font-semibold">
          {run.job.title}
        </h3>
        <bdi className="text-small text-muted">{run.job.company_name ?? "Company not named"}</bdi>
      </div>
      <p>{run.reason}</p>
      <div className="flex flex-wrap items-center gap-4 text-small">
        <Link to={`/jobs/${run.job.id}`} className="font-medium text-primary underline">
          Open the job
        </Link>
        {run.job.apply_url && <SafeLink href={run.job.apply_url}>Open the apply link</SafeLink>}
      </div>
      {OPEN.includes(run.state) && !skipping && (
        <div className="flex flex-wrap gap-2">
          <PrimaryButton
            aria-label={`I applied to ${run.job.title}`}
            disabled={update.isPending}
            onClick={() => update.mutate({ runId: run.id, data: { state: "submitted" } })}
          >
            I applied
          </PrimaryButton>
          <SecondaryButton aria-label={`Skip ${run.job.title}`} onClick={() => setSkipping(true)}>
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
          <PrimaryButton type="submit" disabled={update.isPending}>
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
    </li>
  );
}
