import {
  ApiError,
  type ApplicationListOut,
  type ApplicationOut,
  getGetApplicationTimelineQueryKey,
  getListApplicationsQueryKey,
  getListFollowUpsQueryKey,
  useUpdateApplication,
} from "@careeros/api-client";
import { type InfiniteData, type QueryClient, useQueryClient } from "@tanstack/react-query";

import { STAGE_LABELS } from "../../lib/stages";
import { STAGES, knownStage } from "./stage-groups";

export const CHANGED_ELSEWHERE = "This changed in another tab or device. Reload to see the latest.";

type StageSelectProps = {
  application: ApplicationOut;
  onMoved: (updated: ApplicationOut, from: ApplicationOut["stage"]) => void;
};

/**
 * Puts the server's answer into the cached lists at once, so the next change sends the new version
 * even before the lists load again.
 */
export function cacheApplication(queryClient: QueryClient, updated: ApplicationOut) {
  queryClient.setQueriesData<InfiniteData<ApplicationListOut>>(
    {
      queryKey: getListApplicationsQueryKey(),
      predicate: (query) => query.queryKey.at(-1) === "pages",
    },
    (old) =>
      old && {
        ...old,
        pages: old.pages.map((page) => ({
          ...page,
          items: page.items.map((item) => (item.id === updated.id ? updated : item)),
        })),
      },
  );
}

/** After a change to one application: the lists, the follow-ups and its timeline load again. */
export function reloadTracker(queryClient: QueryClient, applicationId: string) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: getListApplicationsQueryKey() }),
    queryClient.invalidateQueries({ queryKey: getListFollowUpsQueryKey() }),
    queryClient.invalidateQueries({ queryKey: getGetApplicationTimelineQueryKey(applicationId) }),
  ]);
}

/** The Stage dropdown on every row and card. It shows the new stage at once and goes back on an error. */
export function StageSelect({ application, onMoved }: StageSelectProps) {
  const queryClient = useQueryClient();
  const reload = () => reloadTracker(queryClient, application.id);
  const move = useUpdateApplication({
    // The server only changes the version we loaded; an older one gets 409.
    request: { headers: { "If-Match": `"${application.version}"` } },
    mutation: {
      onSuccess: (updated) => {
        cacheApplication(queryClient, updated);
        onMoved(updated, application.stage);
        void reload();
      },
      onError: (error) => {
        if (error instanceof ApiError && error.code === "conflict") return reload();
      },
    },
  });

  const shown = move.isPending ? move.variables.data.stage : application.stage;
  const known = knownStage(shown);
  const conflict = move.error instanceof ApiError && move.error.code === "conflict";

  return (
    <div className="flex flex-col gap-1">
      <select
        aria-label={`Stage for ${application.job.title}`}
        value={known ?? "unknown"}
        // One change at a time: the next one needs the version this one gets back.
        disabled={move.isPending}
        onChange={(event) => {
          const stage = knownStage(event.target.value);
          if (stage && !move.isPending)
            move.mutate({ applicationId: application.id, data: { stage } });
        }}
        className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
      >
        {!known && (
          <option value="unknown" disabled>
            Unknown
          </option>
        )}
        {STAGES.map((stage) => (
          <option key={stage} value={stage}>
            {STAGE_LABELS[stage]}
          </option>
        ))}
      </select>
      {move.isError && (
        <p role="alert" className="text-small text-danger">
          {conflict ? CHANGED_ELSEWHERE : "Could not change the stage. Try again."}
        </p>
      )}
    </div>
  );
}
