import { ApiError, type MailMoveOut, undoMailMove } from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { SecondaryButton } from "../../components/button";
import { STAGE_LABELS } from "../../lib/stages";
import { refreshMail } from "./suggestion-row";

const UNDO_PROBLEMS: Record<string, string> = {
  not_found: "This move can no longer be undone.",
  conflict: "Something changed; refresh and try again.",
};

/**
 * Undo of a stage move a mail made on its own; the server checks the version we loaded. Done or
 * refused, the mail loads again and `reload` reloads whatever else shows the application, so a
 * refused Undo goes away or gets the fresh version. The error stays while the row is shown.
 */
export function UndoMailMove({
  eventId,
  version,
  reload,
  label,
  canUndo = true,
}: {
  eventId: string;
  version: number;
  reload?: () => unknown;
  canUndo?: boolean;
  /** The button's name when no words next to it say what it undoes. */
  label?: string;
}) {
  const queryClient = useQueryClient();
  const undo = useMutation({
    mutationFn: () => undoMailMove(eventId, { headers: { "If-Match": `"${version}"` } }),
    onSettled: () => {
      refreshMail(queryClient);
      return reload?.();
    },
  });
  const code = undo.error instanceof ApiError ? undo.error.code : "";
  return (
    <>
      {canUndo && (
        <SecondaryButton aria-label={label} busy={undo.isPending} onClick={() => undo.mutate()}>
          Undo
        </SecondaryButton>
      )}
      {undo.isError && (
        <span role="alert" className="basis-full text-small text-danger">
          {UNDO_PROBLEMS[code] ?? "That did not work. Try again."}
        </span>
      )}
    </>
  );
}

/** A stage move CareerOS made from this mail on its own, with a one-click Undo. */
export function MovedByMail({ move, version }: { move: MailMoveOut; version: number }) {
  return (
    <p className="flex flex-wrap items-center gap-2 text-small">
      Updated by mail: {STAGE_LABELS[move.from_stage]} → {STAGE_LABELS[move.to_stage]}
      <UndoMailMove eventId={move.event_id} version={version} />
    </p>
  );
}
