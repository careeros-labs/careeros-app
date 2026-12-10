import {
  type FindableInAction,
  type WeeklyPlanIn,
  type WeeklyPlanOut,
  getGetPlanQueryKey,
  useGetPlan,
  useMarkFindable,
  usePutPlan,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

// Your week starts on your own Monday: the browser knows your time zone.
function timeZone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

/** The plan, and saves that send the whole plan back (the API replaces it). */
export function usePlan() {
  const params = { tz: timeZone() };
  const queryClient = useQueryClient();
  const plan = useGetPlan(params);
  const put = usePutPlan();
  const findable = useMarkFindable();
  const keep = (next: WeeklyPlanOut) => queryClient.setQueryData(getGetPlanQueryKey(params), next);

  /** True once saved; false when it failed (the error shows in `failed`). */
  async function save(changes: Partial<WeeklyPlanIn>) {
    const now = plan.data;
    if (!now) return false;
    const data: WeeklyPlanIn = {
      applications_target: now.week.applications_target,
      messages_target: now.week.messages_target,
      day_minutes: now.day.minutes,
      tasks: now.day.tasks,
      ...changes,
    };
    try {
      keep(await put.mutateAsync({ data, params }));
      return true;
    } catch {
      return false;
    }
  }

  function markFindable(action: FindableInAction) {
    findable.mutate({ data: { action }, params }, { onSuccess: keep });
  }

  return { plan, save, markFindable, failed: put.isError || findable.isError };
}
