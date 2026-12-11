import {
  getGetWeeksRhythmQueryKey,
  useGetWeeksRhythm,
  useMarkWeekPaused,
  useMarkWeekReviewed,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { PrimaryButton, SecondaryButton } from "../../components/button";

/** Done: the person looked at the week. Skip: a week off, never held against them. */
export function WeekDone() {
  const queryClient = useQueryClient();
  const rhythm = useGetWeeksRhythm();
  const mutation = {
    onSuccess: () => queryClient.invalidateQueries({ queryKey: getGetWeeksRhythmQueryKey() }),
  };
  const done = useMarkWeekReviewed({ mutation });
  const skip = useMarkWeekPaused({ mutation });
  const thisWeek = rhythm.data?.weeks.at(-1);
  if (!thisWeek) return null;
  const state = thisWeek.state;
  return (
    <section aria-label="This week" className="flex flex-wrap items-center gap-3">
      <PrimaryButton
        disabled={done.isPending || state === "reviewed"}
        onClick={() => done.mutate({ weekStart: thisWeek.week_start })}
      >
        {state === "reviewed" ? "Done for this week" : "Done with this week's review"}
      </PrimaryButton>
      {state !== "reviewed" && (
        <SecondaryButton
          disabled={skip.isPending || state === "paused"}
          onClick={() => skip.mutate({ weekStart: thisWeek.week_start })}
        >
          {state === "paused" ? "This week is skipped" : "Skip this week"}
        </SecondaryButton>
      )}
      <span className="text-small text-muted">{rhythm.data?.text}</span>
    </section>
  );
}
