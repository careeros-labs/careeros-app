import {
  type ReviewAnswerOut,
  type ReviewResumeOut,
  useGetAutopilotRunReview,
} from "@careeros/api-client";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";

const RESUME: Record<ReviewResumeOut["kind"], string> = {
  pinned_version: "Your tailored version for",
  newest_upload: "Your newest resume:",
};

// A legal answer is only ever typed by the person; an unsaved one says so.
function unanswered(item: ReviewAnswerOut): ReactNode {
  if (item.needs_reconfirm)
    return (
      <>
        Your saved answer waits for your “still true”.{" "}
        <Link to="/#legal-reconfirm" className="font-medium text-primary underline">
          Confirm your work status is still true
        </Link>
      </>
    );
  return item.legal
    ? "You answer this on the form · Only you answer this"
    : "You answer this on the form";
}

/** What applying would use: the resume and each form answer, with where it comes from. */
export function RunReview({ runId }: { runId: string }) {
  const review = useGetAutopilotRunReview(runId);
  if (review.isPending)
    return (
      <div
        aria-hidden="true"
        className="h-16 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
      />
    );
  if (!review.data)
    return (
      <LoadError
        what="What we prepared"
        error={review.error}
        onRetry={() => void review.refetch()}
      />
    );
  const { resume, answers, if_ignored } = review.data;
  return (
    <div className="flex flex-col gap-2 rounded-card bg-soft p-3">
      <p className="font-medium">{if_ignored}</p>
      <p>
        {resume
          ? `${RESUME[resume.kind]} ${resume.name}`
          : "No resume yet: add one in Me before you apply."}
      </p>
      <ul aria-label="Answers for the form" className="flex flex-col gap-2">
        {answers.map((item) => (
          <li key={item.key} className="flex flex-col">
            <span>{item.label}</span>
            <span className="text-small text-muted">
              {item.answer ? (
                <>
                  <b className="text-ink">{item.answer}</b> ·{" "}
                  {item.legal
                    ? "from your profile: you gave this answer yourself"
                    : "Sure · from your profile"}
                </>
              ) : (
                unanswered(item)
              )}
            </span>
          </li>
        ))}
      </ul>
      <Link to="/me#answers-heading" className="text-small font-medium text-primary underline">
        Edit saved answers
      </Link>
    </div>
  );
}
