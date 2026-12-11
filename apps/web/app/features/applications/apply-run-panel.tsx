import {
  ApiError,
  type ApplicationOut,
  type ApplyRunOut,
  getListApplyRunsQueryKey,
  useCancelApplyRun,
  useListApplyRuns,
  useMarkApplyRunSubmitted,
  useStartApplyRun,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { reloadTracker } from "./stage-select";

/** The run's state in plain words. A run only records; it never sends anything for you. */
export const RUN_WORDS: Record<ApplyRunOut["state"], string> = {
  queued: "Queued",
  filling: "Filling the form",
  needs_person: "Waiting for you",
  submitted: "You said you submitted it",
  failed: "Failed",
  cancelled: "Cancelled",
};

const isOpen = (run: ApplyRunOut) => ["queued", "filling", "needs_person"].includes(run.state);

/** "Start a run" on one application: the record of one apply attempt. Nothing is sent. */
export function ApplyRunPanel({ application }: { application: ApplicationOut }) {
  const queryClient = useQueryClient();
  const runs = useListApplyRuns(application.id);
  const proofId = useId();
  const [proof, setProof] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const refresh = () => {
    setProblem(null);
    void queryClient.invalidateQueries({ queryKey: getListApplyRunsQueryKey(application.id) });
    return reloadTracker(queryClient, application.id);
  };
  const mutation = {
    onSuccess: refresh,
    onError: (error: unknown) =>
      setProblem(
        error instanceof ApiError && error.code === "already_applied"
          ? "You already applied to this job. Open that application instead."
          : "That did not work. Reload and try again.",
      ),
  };
  const start = useStartApplyRun({ mutation });
  const submitted = useMarkApplyRunSubmitted({ mutation });
  const cancel = useCancelApplyRun({ mutation });
  const latest = runs.data?.items[0];
  const open = latest && isOpen(latest) ? latest : undefined;

  return (
    <section aria-label="Apply run" className="flex flex-col gap-2 rounded-xl bg-soft p-3">
      <h3 className="font-semibold">Apply run</h3>
      {runs.isPending ? (
        <p className="text-muted">Loading…</p>
      ) : runs.isError ? (
        <p role="alert">The runs could not be loaded.</p>
      ) : open ? (
        <>
          <p>
            <span className="font-medium">{RUN_WORDS[open.state]}</span>
            {open.reason && <span>{`. ${open.reason}`}</span>}
          </p>
          <div className="flex flex-wrap items-end gap-2">
            <label htmlFor={proofId} className="flex flex-col gap-1 text-small">
              Confirmation text (optional)
              <input
                id={proofId}
                value={proof}
                maxLength={2000}
                onChange={(event) => setProof(event.target.value)}
                className="min-h-11 rounded-xl border border-line-strong bg-surface px-3 text-body md:min-h-8"
              />
            </label>
            <PrimaryButton
              busy={submitted.isPending}
              onClick={() =>
                submitted.mutate({
                  runId: open.id,
                  data: proof.trim() ? { proof_text: proof.trim() } : {},
                })
              }
            >
              I submitted it
            </PrimaryButton>
            <SecondaryButton
              busy={cancel.isPending}
              onClick={() => cancel.mutate({ runId: open.id })}
            >
              Cancel run
            </SecondaryButton>
          </div>
        </>
      ) : (
        <>
          {latest && (
            <p>
              Last run: <span className="font-medium">{RUN_WORDS[latest.state]}</span>
            </p>
          )}
          <p className="text-small text-muted">
            Nothing is sent for you. The browser helper fills the form; you press Submit.
          </p>
          <div>
            <SecondaryButton
              busy={start.isPending}
              onClick={() =>
                start.mutate({ applicationId: application.id, data: { start_now: true } })
              }
            >
              Start a run
            </SecondaryButton>
          </div>
        </>
      )}
      {problem && <p role="alert">{problem}</p>}
    </section>
  );
}
