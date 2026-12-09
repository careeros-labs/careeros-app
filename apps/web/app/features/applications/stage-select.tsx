import {
  ApiError,
  type ApplicationOut,
  getListApplicationsQueryKey,
  useUpdateApplication,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { STAGE_LABELS } from "../../lib/stages";
import { STAGES, knownStage } from "./stage-groups";

type StageSelectProps = {
  application: ApplicationOut;
  onMoved: (updated: ApplicationOut, from: ApplicationOut["stage"]) => void;
};

/** The Stage dropdown on every row and card. It shows the new stage at once and goes back on an error. */
export function StageSelect({ application, onMoved }: StageSelectProps) {
  const queryClient = useQueryClient();
  const reload = () => queryClient.invalidateQueries({ queryKey: getListApplicationsQueryKey() });
  const move = useUpdateApplication({
    // The server only changes the version we loaded; an older one gets 409.
    request: { headers: { "If-Match": `"${application.version}"` } },
    mutation: {
      onSuccess: (updated) => {
        onMoved(updated, application.stage);
        return reload();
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
        onChange={(event) => {
          const stage = knownStage(event.target.value);
          if (stage) move.mutate({ applicationId: application.id, data: { stage } });
        }}
        className="min-h-9 rounded-full border border-line-strong bg-surface px-3"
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
          {conflict
            ? "This changed in another tab or device. Reload to see the latest."
            : "Could not change the stage. Try again."}
        </p>
      )}
    </div>
  );
}
