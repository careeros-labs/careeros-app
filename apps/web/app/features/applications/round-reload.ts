import {
  ApiError,
  getGetTodayQueryKey,
  getListInterviewRoundsQueryKey,
  getListInterviewsQueryKey,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { CHANGED_ELSEWHERE } from "./stage-select";

/** After any change: this application's rounds, the Interviews lists and Today load again. */
export function useReloadRounds(applicationId: string) {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: getListInterviewRoundsQueryKey(applicationId) }),
      queryClient.invalidateQueries({ queryKey: getListInterviewsQueryKey() }),
      queryClient.invalidateQueries({ queryKey: getGetTodayQueryKey() }),
    ]);
}

export function failureText(error: unknown, otherwise = "Could not save the round. Try again.") {
  if (!error) return null;
  return error instanceof ApiError && error.code === "conflict" ? CHANGED_ELSEWHERE : otherwise;
}
