import {
  type JobCard,
  getGetJobQueryKey,
  getSearchJobsQueryKey,
  useCreateApplication,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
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

/** Save shows "Saved" at once; on an error it comes back with a message. */
export function SaveButton({ job }: { job: Pick<JobCard, "id" | "title" | "my_application"> }) {
  const save = useSaveJob();

  // The stage itself shows in the job's status pills.
  if (job.my_application) {
    return (
      <Link to="/applications" className="font-medium text-primary underline">
        Open in Applications
      </Link>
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
