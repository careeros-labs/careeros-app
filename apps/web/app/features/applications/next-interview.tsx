import { useGetMe, useListInterviews } from "@careeros/api-client";
import { Link } from "react-router";

import { InterviewCard } from "./interviews-tab";

/** Today: the next round still to come. Hidden while loading and when there is none. */
export function NextInterview() {
  const tracker = useGetMe().data?.flags.tracker === true;
  const next = useListInterviews({ upcoming: true, limit: 1 }, { query: { enabled: tracker } });
  const interview = next.data?.items[0];
  if (!next.isError && !interview) return null;
  return (
    <section aria-labelledby="next-interview-heading" className="flex flex-col gap-3">
      <h2 id="next-interview-heading" className="text-h2 font-semibold">
        Next interview
      </h2>
      {interview ? (
        <InterviewCard interview={interview} />
      ) : (
        <p role="alert">
          Your next interview could not be loaded.{" "}
          <button type="button" onClick={() => void next.refetch()} className="underline">
            Try again
          </button>
        </p>
      )}
      <Link to="/applications?tab=interviews" className="text-small text-primary underline">
        All interviews
      </Link>
    </section>
  );
}
