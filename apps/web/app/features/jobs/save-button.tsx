import {
  ApiError,
  type JobCard,
  type JobDetail,
  getApplication,
  getGetJobQueryKey,
  getSearchJobsQueryKey,
  updateApplication,
  useCreateApplication,
  useDeleteApplication,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";

/** Saves a job to Applications, then asks again so the job, its row and its card show the new stage. */
export function useSaveJob() {
  const queryClient = useQueryClient();
  return useCreateApplication({
    mutation: {
      onSuccess: (_, { data }) =>
        Promise.all([
          queryClient.invalidateQueries({ queryKey: getGetJobQueryKey(data.job_id) }),
          queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey() }),
        ]),
    },
  });
}

const UNDO_MS = 10_000;
const HAS_HISTORY =
  "This job has history now, so it stays in Applications. Move it to Withdrawn instead.";

/** Save shows "Saved · Undo" for 10 seconds; a job that is only saved can be unsaved later. */
export function SaveButton({ job }: { job: Pick<JobCard, "id" | "title" | "my_application"> }) {
  const queryClient = useQueryClient();
  // Ask again so the job, its row and its card show the new stage.
  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: getGetJobQueryKey(job.id) }),
      queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey() }),
    ]);
  // The application a fresh save made, while its Undo is offered.
  const [undoFor, setUndoFor] = useState<string | null>(null);
  const save = useCreateApplication({
    mutation: {
      onSuccess: (application) => {
        setUndoFor(application.id);
        return refresh();
      },
    },
  });
  const unsave = useDeleteApplication({
    mutation: {
      onSuccess: () => {
        setUndoFor(null);
        save.reset();
        // Gone at once, so a second click never reaches an application that no longer exists.
        queryClient.setQueryData<JobDetail>(
          getGetJobQueryKey(job.id),
          (old) => old && { ...old, my_application: null },
        );
        return refresh();
      },
    },
  });
  // A job with history cannot be unsaved; withdrawing it is the honest way to put it away.
  const withdraw = useMutation({
    mutationFn: async (applicationId: string) => {
      const current = await getApplication(applicationId);
      return updateApplication(
        applicationId,
        { stage: "withdrawn" },
        { headers: { "If-Match": `"${current.version}"` } },
      );
    },
    onSuccess: () => {
      unsave.reset();
      return refresh();
    },
  });
  useEffect(() => {
    if (!undoFor) return;
    const offer = setTimeout(() => setUndoFor(null), UNDO_MS);
    return () => clearTimeout(offer);
  }, [undoFor]);

  const hasHistory =
    unsave.error instanceof ApiError && unsave.error.code === "application_has_history";
  const problem = unsave.isError && (
    <>
      <span role="alert" className="text-danger">
        {hasHistory ? HAS_HISTORY : "Could not unsave. Try again."}
      </span>
      {hasHistory && unsave.variables && (
        <SecondaryButton
          aria-label={`Move ${job.title} to Withdrawn`}
          busy={withdraw.isPending}
          onClick={() => withdraw.mutate(unsave.variables.applicationId)}
        >
          Move to Withdrawn
        </SecondaryButton>
      )}
      {withdraw.isError && (
        <span role="alert" className="text-danger">
          Could not move it. Try again.
        </span>
      )}
    </>
  );

  if (undoFor) {
    return (
      <span className="inline-flex flex-wrap items-center gap-2">
        <span className="font-medium">Saved</span>·
        <SecondaryButton
          aria-label={`Undo save of ${job.title}`}
          busy={unsave.isPending}
          onClick={() => unsave.mutate({ applicationId: undoFor })}
        >
          Undo
        </SecondaryButton>
        <Link to="/applications" className="font-medium text-primary underline">
          Open in Applications
        </Link>
        {problem}
      </span>
    );
  }
  const mine = job.my_application;
  if (mine) {
    // The stage itself shows in the job's status pills.
    return (
      <span className="inline-flex flex-wrap items-center gap-2">
        <Link to="/applications" className="font-medium text-primary underline">
          Open in Applications
        </Link>
        {mine.stage === "saved" && (
          <SecondaryButton
            aria-label={`Unsave ${job.title}`}
            busy={unsave.isPending}
            onClick={() => unsave.mutate({ applicationId: mine.id })}
          >
            Unsave
          </SecondaryButton>
        )}
        {problem}
      </span>
    );
  }
  if (save.isPending || save.isSuccess) return <span className="font-medium">Saved</span>;
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <SecondaryButton
        aria-label={`Save ${job.title}`}
        onClick={() => save.mutate({ data: { job_id: job.id } })}
      >
        Save
      </SecondaryButton>
      {save.isError && (
        <span role="alert" className="text-danger">
          Could not save. Try again.
        </span>
      )}
    </span>
  );
}
