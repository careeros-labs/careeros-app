import { ApiError, type MailMoveOut, undoMailMove } from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { SecondaryButton } from "../../components/button";
import { STAGE_LABELS } from "../../lib/stages";
import { refreshMail } from "./suggestion-row";

/** A stage move CareerOS made from this mail on its own, with a one-click Undo. */
export function MovedByMail({ move, version }: { move: MailMoveOut; version: number }) {
  const queryClient = useQueryClient();
  const undo = useMutation({
    mutationFn: () => undoMailMove(move.event_id, { headers: { "If-Match": `"${version}"` } }),
    onSuccess: () => refreshMail(queryClient),
  });
  const code = undo.error instanceof ApiError ? undo.error.code : "";
  return (
    <>
      <p className="flex flex-wrap items-center gap-2 text-small">
        Updated by mail: {STAGE_LABELS[move.from_stage]} → {STAGE_LABELS[move.to_stage]}
        <SecondaryButton busy={undo.isPending} onClick={() => undo.mutate()}>
          Undo
        </SecondaryButton>
      </p>
      {undo.isError && (
        <p role="alert" className="text-small text-danger">
          {code === "conflict" || code === "not_found"
            ? "The application changed since. Reload to see the latest."
            : "That did not work. Try again."}
        </p>
      )}
    </>
  );
}
