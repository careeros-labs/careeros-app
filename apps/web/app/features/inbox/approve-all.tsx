import { type MailMessageOut, confirmMailSuggestion } from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { SecondaryButton } from "../../components/button";
import { refreshMail } from "./suggestion-row";
import { isFlagged } from "./triage-line";

const LIVE = new Set(["interview", "offer", "negotiating"]);

/** "Approve all" for the stage moves waiting in the list (CO-TRK-07). Each move is confirmed on
 * its own with the application version the list showed, so one that changed since gets 409 and is
 * left for the person; nothing is overwritten. Rounds, links and a rejection after an interview
 * still need their own answer. */
export function ApproveAll({ mails }: { mails: MailMessageOut[] }) {
  const queryClient = useQueryClient();
  // A scam-risk mail keeps its moves until the person reports it as fine.
  const all = mails
    .filter((mail) => !isFlagged(mail))
    .flatMap((mail) => mail.suggestions.filter((s) => s.kind === "stage" && s.application));
  // A rejection after an interview may hide a live job: the person looks at each one alone.
  const risky = (s: (typeof all)[number]) =>
    s.proposed_stage === "rejected" && LIVE.has(s.application?.stage ?? "");
  const moves = all.filter((s) => !risky(s));
  const kept = all.length - moves.length;
  const approve = useMutation({
    mutationFn: async () => {
      let moved = 0;
      for (const s of moves) {
        // One at a time: two moves of one application must not race each other.
        const headers = { "If-Match": `"${s.application?.version}"` };
        moved += await confirmMailSuggestion(s.id, { headers }).then(
          () => 1,
          () => 0,
        );
      }
      return { moved, left: moves.length - moved };
    },
    onSettled: () => refreshMail(queryClient),
  });
  if (moves.length < 2 && !approve.data && kept === 0) return null;
  const result = approve.data;
  return (
    <div className="mb-2 flex flex-wrap items-center gap-3 px-2">
      {moves.length >= 2 && (
        <SecondaryButton busy={approve.isPending} onClick={() => approve.mutate()}>
          Approve all {moves.length} moves
        </SecondaryButton>
      )}
      {kept > 0 && (
        <p className="text-small">
          {kept} {kept === 1 ? "rejection" : "rejections"} after an interview{" "}
          {kept === 1 ? "is" : "are"} left for you.
        </p>
      )}
      {result && (
        <output className="text-small">
          Moved {result.moved}.
          {result.left > 0 && ` ${result.left} changed since, so check it yourself.`}
        </output>
      )}
    </div>
  );
}
