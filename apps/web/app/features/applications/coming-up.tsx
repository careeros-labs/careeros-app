import {
  type InterviewOut,
  type QuestionReview,
  type RoundNudge,
  getGetTodayQueryKey,
  useMarkQuestionReviewed,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { type BlockStatus, blockStatus } from "../../lib/block-status";
import { LoadError } from "../../lib/load-error";
import { AfterRound } from "./after-round";
import { InterviewCard } from "./interviews-tab";
import { failureText } from "./round-reload";
import { useTrackerToday } from "./waiting-applications";

function useComingUp() {
  const { off, today } = useTrackerToday();
  return {
    off,
    today,
    rounds: today.data?.interviews_soon ?? [],
    debriefs: today.data?.debriefs_due ?? [],
    reviews: today.data?.reviews_due ?? [],
    nudges: today.data?.round_nudges ?? [],
  };
}

export function useComingUpStatus(): BlockStatus {
  const { off, today, rounds, debriefs, reviews, nudges } = useComingUp();
  return off
    ? "empty"
    : blockStatus(today, rounds.length + debriefs.length + reviews.length + nudges.length);
}

/** CO-INT-04: rounds that ended 2 hours ago or more without a question list, and questions that
 * felt weak, back on their review day. */
function AfterInterviews({
  debriefs,
  reviews,
  nudges,
}: {
  debriefs: InterviewOut[];
  reviews: QuestionReview[];
  nudges: RoundNudge[];
}) {
  const queryClient = useQueryClient();
  const reviewed = useMarkQuestionReviewed({
    mutation: {
      onSettled: () => queryClient.invalidateQueries({ queryKey: getGetTodayQueryKey() }),
    },
  });
  return (
    <>
      {debriefs.length > 0 && (
        <ul aria-label="Questions to write down" className="flex flex-col gap-3">
          {debriefs.map((round) => (
            <li key={round.id} className="flex flex-col gap-1">
              <p className="font-medium">1 minute: which questions did they ask?</p>
              <InterviewCard interview={round} />
              <AfterRound round={round} />
            </li>
          ))}
        </ul>
      )}
      {nudges.length > 0 && (
        <ul aria-label="Notes to send after interviews" className="flex flex-col gap-2">
          {nudges.map((n) => (
            <li key={`${n.round_id} ${n.kind}`} className="flex flex-wrap items-center gap-2">
              <span className="min-w-48 flex-1">
                {n.kind === "thank_you" ? "Thank-you" : "Follow-up"} note to{" "}
                <bdi>{n.job.company_name || n.job.title}</bdi> is ready to send
              </span>
              <Link
                to="/applications?tab=interviews"
                aria-label={`Open the interview with ${n.job.company_name || n.job.title}`}
                className="inline-flex min-h-11 items-center text-small text-primary underline"
              >
                Open the interview
              </Link>
            </li>
          ))}
        </ul>
      )}
      {reviews.length > 0 && (
        <ul aria-label="Questions to go over again" className="flex flex-col gap-2">
          {reviews.map((q) => (
            <li
              key={`${q.round_id} ${q.question}`}
              className="flex flex-wrap items-center gap-2 rounded-2xl border border-line bg-surface p-4"
            >
              <span className="min-w-48 flex-1">
                <bdi>{q.question}</bdi>
                <span className="block text-small text-muted">
                  Felt weak
                  {q.skill && (
                    <>
                      {" "}
                      · <bdi>{q.skill}</bdi>
                    </>
                  )}{" "}
                  · <bdi>{q.job.title}</bdi>
                  {q.job.company_name && (
                    <>
                      {" "}
                      at <bdi>{q.job.company_name}</bdi>
                    </>
                  )}{" "}
                  · review {q.step + 1} of 4
                </span>
              </span>
              <SecondaryButton
                aria-label={`I went over it: ${q.question}`}
                busy={reviewed.isPending && reviewed.variables.data.question === q.question}
                onClick={() =>
                  reviewed.mutate({
                    roundId: q.round_id,
                    data: { question: q.question, step: q.step },
                  })
                }
              >
                I went over it
              </SecondaryButton>
            </li>
          ))}
        </ul>
      )}
      {reviewed.isError && (
        <p role="alert" className="text-small text-danger">
          {failureText(reviewed.error, "Could not save that. Try again.")}
        </p>
      )}
    </>
  );
}

export function ComingUp() {
  const { off, today, rounds, debriefs, reviews, nudges } = useComingUp();
  if (off) return null;
  let body;
  if (today.isPending) body = <p className="text-muted">Loading your interviews…</p>;
  else if (today.isError) {
    body = (
      <LoadError what="Your interviews" error={today.error} onRetry={() => void today.refetch()} />
    );
  } else {
    body = (
      <>
        <AfterInterviews debriefs={debriefs} reviews={reviews} nudges={nudges} />
        {rounds.length === 0 ? (
          <p className="text-muted">No interviews in the next 7 days.</p>
        ) : rounds.length === 1 ? (
          <p className="text-muted">No other interviews in the next 7 days.</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {/* The first round is the Next interview card above, so it is not said twice. */}
            {rounds.slice(1).map((round) => (
              <li key={round.id}>
                <InterviewCard interview={round} />
              </li>
            ))}
          </ul>
        )}
      </>
    );
  }
  return (
    <section aria-labelledby="coming-up-heading" className="flex flex-col gap-3">
      <h2 id="coming-up-heading" className="text-h2 font-semibold">
        Coming up
      </h2>
      {body}
      <Link to="/applications?tab=interviews" className="text-small text-primary underline">
        All interviews
      </Link>
    </section>
  );
}
