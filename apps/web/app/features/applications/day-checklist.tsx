import {
  type RoundOut,
  RoundOutChecklistItem,
  useUpdateInterviewRound,
} from "@careeros/api-client";

import { Checkbox } from "../../components/checkbox";
import { failureText, useReloadRounds } from "./round-reload";

export const CHECKLIST_LABELS: Record<RoundOutChecklistItem, string> = {
  id_ready: "My photo ID is ready",
  camera_on: "My camera and microphone work",
  quiet_room: "I am in a quiet room",
  no_ai: "I use no AI during the interview",
};

/** A change to one round, sent with the version that was loaded (an older one gets 409). */
export function useChangeRound(round: RoundOut) {
  const reload = useReloadRounds(round.application_id);
  return useUpdateInterviewRound({
    request: { headers: { "If-Match": `"${round.version}"` } },
    mutation: { onSettled: reload },
  });
}

export function DayChecklist({ round }: { round: RoundOut }) {
  const change = useChangeRound(round);
  // While saving, show the tick the person just made.
  const ticked = (change.isPending && change.variables.data.checklist) || round.checklist || [];
  const items = Object.values(RoundOutChecklistItem);
  return (
    <details>
      <summary className="cursor-pointer text-small font-medium">
        Interview-day checklist ({ticked.length} of {items.length})
      </summary>
      <fieldset disabled={change.isPending} className="mt-2 flex flex-col gap-1">
        <legend className="sr-only">Interview-day checklist</legend>
        {items.map((item) => (
          <Checkbox
            key={item}
            label={CHECKLIST_LABELS[item]}
            checked={ticked.includes(item)}
            onChange={(on) =>
              change.mutate({
                roundId: round.id,
                data: { checklist: on ? [...ticked, item] : ticked.filter((x) => x !== item) },
              })
            }
          />
        ))}
      </fieldset>
      {change.isError && (
        <p role="alert" className="text-small text-danger">
          {failureText(change.error)}
        </p>
      )}
    </details>
  );
}
