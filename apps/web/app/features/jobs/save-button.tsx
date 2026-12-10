import {
  ApiError,
  type JobCard,
  getGetJobQueryKey,
  getSearchJobsQueryKey,
  useCreateApplication,
  useDeleteApplication,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";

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
        return refresh();
      },
    },
  });
  useEffect(() => {
    if (!undoFor) return;
    const offer = setTimeout(() => setUndoFor(null), UNDO_MS);
    return () => clearTimeout(offer);
  }, [undoFor]);

  const problem = unsave.isError && (
    <span role="alert" className="text-danger">
      {unsave.error instanceof ApiError && unsave.error.code === "application_has_history"
        ? HAS_HISTORY
        : "Could not unsave. Try again."}
    </span>
  );

  if (undoFor) {
    return (
      <span className="inline-flex flex-wrap items-center gap-2">
        <span className="font-medium">Saved</span>·
        <SecondaryButton
          busy={unsave.isPending}
          onClick={() => unsave.mutate({ applicationId: undoFor })}
        >
          Undo
        </SecondaryButton>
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
  if (save.isPending) return <span className="font-medium">Saved</span>;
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
