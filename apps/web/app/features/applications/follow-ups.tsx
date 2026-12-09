import {
  ApiError,
  type ApplicationOut,
  type FollowUpOut,
  getApplication,
  updateApplication,
  useListFollowUps,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { daysAgo } from "../../lib/days-ago";
import { STAGE_LABELS } from "../../lib/stages";
import { CHANGED_ELSEWHERE, cacheApplication, reloadTracker } from "./stage-select";

/** Prepares for a no before it comes: fixed words, with the next step beside them. */
export function SilenceIsNormal() {
  return (
    <p className="text-small">
      <span>Silence or a no is normal, not a verdict. Many good applications get no answer.</span>{" "}
      <Link to="/jobs" className="font-medium text-primary underline">
        Find the next good match
      </Link>
    </p>
  );
}

const NO_REPLY_MS = 14 * 86_400_000;

type OnMoved = (updated: ApplicationOut, from: ApplicationOut["stage"]) => void;

/** Only a suggestion: the stage changes when the person clicks, and the Undo toast can take it back. */
function MoveToNoReply({ item, onMoved }: { item: FollowUpOut; onMoved: OnMoved }) {
  const queryClient = useQueryClient();
  const move = useMutation({
    mutationFn: async () => {
      // A follow-up carries no version, and the stage change needs the one the server has now.
      const current = await getApplication(item.application_id);
      const updated = await updateApplication(
        item.application_id,
        { stage: "ghosted" },
        { headers: { "If-Match": `"${current.version}"` } },
      );
      return { updated, from: current.stage };
    },
    onSuccess: ({ updated, from }) => {
      cacheApplication(queryClient, updated);
      onMoved(updated, from);
    },
    onSettled: () => reloadTracker(queryClient, item.application_id),
  });
  const conflict = move.error instanceof ApiError && move.error.code === "conflict";
  return (
    <div className="flex flex-wrap items-center gap-2">
      <SecondaryButton
        aria-label={`Move to No reply: ${item.job.title}`}
        disabled={move.isPending}
        onClick={() => move.mutate()}
      >
        Move to No reply
      </SecondaryButton>
      {move.isError && (
        <p role="alert" className="text-small text-danger">
          {conflict ? CHANGED_ELSEWHERE : "Could not move it. Try again."}
        </p>
      )}
    </div>
  );
}

/** Applications that went quiet: time to follow up, or "looks like no reply is coming". */
export function FollowUps({ onMoved }: { onMoved: OnMoved }) {
  const followUps = useListFollowUps();
  const [now] = useState(() => new Date());

  if (followUps.isPending) return null;
  if (followUps.isError) {
    return (
      <p role="alert" className="mb-4">
        Follow-ups could not be loaded.{" "}
        <button type="button" onClick={() => void followUps.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  }
  const items = followUps.data.items;
  if (items.length === 0) return <p className="mb-4 text-muted">No follow-ups due.</p>;
  // last_activity_at is the last timeline row, so 14 days past it means no reply in that time.
  const noReply = (item: FollowUpOut) =>
    now.getTime() - new Date(item.last_activity_at).getTime() >= NO_REPLY_MS;

  return (
    <section aria-labelledby="follow-ups-heading" className="mb-4 rounded-card bg-soft p-4">
      <h2 id="follow-ups-heading" className="mb-2 font-semibold">
        Follow-ups ({items.length})
      </h2>
      <ul className="flex flex-col gap-3">
        {items.map((item) => (
          <li key={item.application_id} className="flex flex-col gap-1">
            <span className="flex flex-wrap gap-x-2">
              <Link to={`/jobs/${item.job.id}`} dir="auto" className="font-medium underline">
                {item.job.title}
              </Link>
              <bdi className="text-muted">{item.job.company_name ?? "Company not stated"}</bdi>
              <span className="text-muted">· {STAGE_LABELS[item.stage]}</span>
              {noReply(item) && (
                <span className="rounded-full border border-line px-2 text-small">
                  No reply (normal)
                </span>
              )}
            </span>
            <span className="text-small">
              {item.reason === "maybe_ghosted"
                ? "Looks like no reply is coming."
                : "Time to follow up."}{" "}
              Last news {daysAgo(item.last_activity_at, now)}.
            </span>
            {item.reason === "maybe_ghosted" && <MoveToNoReply item={item} onMoved={onMoved} />}
          </li>
        ))}
      </ul>
      {items.some((item) => item.reason === "maybe_ghosted" || noReply(item)) && (
        <SilenceIsNormal />
      )}
    </section>
  );
}
