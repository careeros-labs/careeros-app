import {
  type MailOutboxOut,
  getListMailOutboxQueryKey,
  useListMailOutbox,
  useUndoMailReply,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { SecondaryButton } from "../../components/button";
import { errorCode } from "../auth/query-client";
import { arrivedAgo, useNow } from "../jobs/from-mail";
import { LoadError } from "../../lib/load-error";

// shortcut: the newest 25 automatic replies only; add "Show older" with next_cursor if people
// look further back here.
const SHOWN = 25;
const MINUTE_MS = 60_000;

function when(reply: MailOutboxOut, now: Date): string {
  if (reply.status === "held") {
    const minutes = Math.ceil((new Date(reply.send_after).getTime() - now.getTime()) / MINUTE_MS);
    return minutes > 0 ? `Sends in ${minutes} min unless you undo it.` : "Sending soon.";
  }
  // The server says when a send was cut off midway and may or may not have reached Gmail.
  if (reply.status === "sending") return reply.reason_text ?? "Sending now.";
  if (reply.status === "sent" && reply.sent_at) return `Sent ${arrivedAgo(reply.sent_at, now)}.`;
  if (reply.status === "undone") return "You undid it; it was never sent.";
  return `Not sent: ${reply.reason_text ?? "a rule stopped it."}`;
}

function OutboxRow({ reply, now }: { reply: MailOutboxOut; now: Date }) {
  const queryClient = useQueryClient();
  const undo = useUndoMailReply({
    mutation: {
      onSettled: () =>
        void queryClient.invalidateQueries({ queryKey: getListMailOutboxQueryKey() }),
    },
  });
  return (
    <li className="flex flex-col gap-1 rounded-card border border-line p-3">
      <p className="text-small text-muted">
        To <bdi>{reply.to_address}</bdi> · Re: <bdi>{reply.subject || "(no subject)"}</bdi>
      </p>
      {/* Once sent, the server's notice says what was done, in the timeline's own words. */}
      {reply.notice ? (
        <p className="text-small">{reply.notice}</p>
      ) : (
        reply.text && <p className="whitespace-pre-wrap text-small">{reply.text}</p>
      )}
      <p className="text-small font-medium">{when(reply, now)}</p>
      {reply.status === "held" && (
        <SecondaryButton
          disabled={undo.isPending}
          onClick={() => undo.mutate({ outboxId: reply.id })}
        >
          {undo.isPending ? "Undoing…" : "Undo"}
        </SecondaryButton>
      )}
      {undo.isError && (
        <p role="alert" className="text-danger">
          {errorCode(undo.error) === "reply_not_held"
            ? "Too late: this reply is no longer waiting."
            : "Could not undo it. Try again."}
        </p>
      )}
    </li>
  );
}

/** Automatic replies (founders only): each held one with its countdown and Undo, then what was
 * sent, undone or stopped, and why. */
export function OutboxList() {
  const replies = useListMailOutbox({ limit: SHOWN }, { query: { refetchInterval: MINUTE_MS } });
  const now = useNow();
  let body;
  if (replies.isPending) body = <p className="text-muted">Loading…</p>;
  else if (replies.isError) {
    body = (
      <LoadError
        what="Your automatic replies"
        error={replies.error}
        onRetry={() => void replies.refetch()}
      />
    );
  } else if (replies.data.items.length === 0) {
    body = <p className="text-muted">No automatic replies yet.</p>;
  } else {
    body = (
      <ul aria-label="Automatic replies" className="flex flex-col gap-2">
        {replies.data.items.map((reply) => (
          <OutboxRow key={reply.id} reply={reply} now={now} />
        ))}
      </ul>
    );
  }
  return (
    <section aria-labelledby="outbox-heading" className="mb-6 flex flex-col gap-2">
      <h2 id="outbox-heading" className="text-h2 font-semibold">
        Outbox
      </h2>
      {body}
    </section>
  );
}
