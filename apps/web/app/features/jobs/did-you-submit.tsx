import {
  getGetJobQueryKey,
  getListApplicationsQueryKey,
  getSearchJobsQueryKey,
  useMarkApplicationSubmitted,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import "../../components/foundation.css";

/**
 * After Apply: "Did you submit it?" Only Yes records anything (the application as applied, with
 * today's date and the resume version sent); Not yet puts the question away.
 */
export function DidYouSubmit({
  job,
  onDone,
}: {
  job: { id: string; title: string };
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const submit = useMarkApplicationSubmitted({
    mutation: {
      onSuccess: () =>
        Promise.all(
          [getListApplicationsQueryKey(), getGetJobQueryKey(job.id), getSearchJobsQueryKey()].map(
            (queryKey) => queryClient.invalidateQueries({ queryKey }),
          ),
        ),
    },
  });
  return (
    <section
      aria-label={`Did you submit ${job.title}?`}
      className="undo-toast fixed left-4 z-30 flex flex-wrap items-center gap-3 rounded-2xl border border-line-strong bg-surface p-3 pl-4 text-body text-ink shadow-lg"
    >
      {submit.isSuccess ? (
        <>
          <output>Marked Applied: {job.title}.</output>
          <SecondaryButton onClick={onDone}>Close</SecondaryButton>
        </>
      ) : (
        <>
          <p>
            Did you submit <bdi className="font-medium">{job.title}</bdi>?
          </p>
          <PrimaryButton
            busy={submit.isPending}
            onClick={() => submit.mutate({ data: { job_id: job.id } })}
          >
            Yes, I submitted it
          </PrimaryButton>
          <SecondaryButton onClick={onDone}>Not yet</SecondaryButton>
          {submit.isError && (
            <p role="alert" className="text-danger">
              Could not record it. Try again.
            </p>
          )}
        </>
      )}
    </section>
  );
}
