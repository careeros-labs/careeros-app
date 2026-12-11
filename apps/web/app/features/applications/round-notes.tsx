import {
  type RoundDraft,
  type RoundOut,
  getGetAfterRoundDraftsQueryKey,
  getGetTodayQueryKey,
  useGetAfterRoundDrafts,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { useChangeRound } from "./day-checklist";
import { failureText } from "./round-reload";

type Kind = "thank_you" | "follow_up";

function Note({ round, kind, draft }: { round: RoundOut; kind: Kind; draft: RoundDraft }) {
  const queryClient = useQueryClient();
  const change = useChangeRound(round);
  const [said, setSaid] = useState("");
  const id = useId();
  const title = kind === "thank_you" ? "Thank-you note to send" : "Follow-up note to send";
  const markSent = () => {
    const was = round.debrief ?? {};
    const today = new Date().toLocaleDateString("en-CA");
    const debrief =
      kind === "thank_you"
        ? { ...was, thank_you_sent: true }
        : { ...was, follow_ups_sent: [...(was.follow_ups_sent ?? []), today] };
    change.mutate(
      { roundId: round.id, data: { debrief } },
      {
        onSettled: () => {
          void queryClient.invalidateQueries({
            queryKey: getGetAfterRoundDraftsQueryKey(round.id),
          });
          void queryClient.invalidateQueries({ queryKey: getGetTodayQueryKey() });
        },
      },
    );
  };
  return (
    <fieldset aria-label={title} className="flex flex-col gap-1">
      <p className="text-small font-medium">{title}</p>
      <p className="text-small text-muted">
        A draft only: copy it into your own email. CareerOS never sends it.
      </p>
      <p className="text-small" dir="auto">
        {draft.subject}
      </p>
      <textarea
        id={id}
        aria-label={`${title}: text`}
        readOnly
        rows={8}
        value={draft.body}
        className="min-h-9 rounded-xl border border-line-strong bg-surface px-3 py-2"
      />
      <div className="flex flex-wrap items-center gap-2">
        <SecondaryButton
          onClick={() =>
            navigator.clipboard.writeText(draft.body).then(
              () => setSaid("Copied. CareerOS never sends it."),
              () => setSaid("Could not copy. Select the text and copy it."),
            )
          }
        >
          Copy note
        </SecondaryButton>
        <PrimaryButton busy={change.isPending} onClick={markSent}>
          Mark as sent
        </PrimaryButton>
        <output className="text-small">{said}</output>
      </div>
      {change.isError && (
        <p role="alert" className="text-small text-danger">
          {failureText(change.error)}
        </p>
      )}
    </fieldset>
  );
}

/** CO-INT-08: the thank-you and follow-up drafts that are due. You send them yourself, then mark
 * them sent here so the reminder stops. */
export function RoundNotes({ round }: { round: RoundOut }) {
  const drafts = useGetAfterRoundDrafts(round.id);
  const { thank_you: thanks, follow_up: follow } = drafts.data ?? {};
  if (!thanks && !follow) return null;
  return (
    <div className="flex flex-col gap-3">
      {thanks && <Note round={round} kind="thank_you" draft={thanks} />}
      {follow && <Note round={round} kind="follow_up" draft={follow} />}
    </div>
  );
}
