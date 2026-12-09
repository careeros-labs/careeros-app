import {
  type ApplicationOut,
  getListApplicationsQueryKey,
  updateApplication,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useListKeys } from "../../shell/list-keys";
import { cacheApplication } from "./stage-select";

/**
 * J / K move through the rows or cards; A marks a saved job Applied (with the usual Undo), E moves to the
 * row's Stage select. Says whether the last A failed.
 */
export function useApplicationKeys(
  items: ApplicationOut[],
  onMoved: (updated: ApplicationOut, from: ApplicationOut["stage"]) => void,
): boolean {
  const queryClient = useQueryClient();
  // The generated hook fixes If-Match when it renders; here the version is known only at the key press.
  const markApplied = useMutation({
    mutationFn: (application: ApplicationOut) =>
      updateApplication(
        application.id,
        { stage: "applied" },
        { headers: { "If-Match": `"${application.version}"` } },
      ),
    onSuccess: (updated, application) => {
      cacheApplication(queryClient, updated);
      onMoved(updated, application.stage);
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: getListApplicationsQueryKey() }),
  });
  useListKeys({
    a: (id) => {
      const application = items.find((item) => item.id === id);
      if (application?.stage === "saved") markApplied.mutate(application);
    },
    e: (_, row) => row.querySelector("select")?.focus(),
  });
  return markApplied.isError;
}
