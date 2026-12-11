import {
  type ActivityItemOut,
  getApplication,
  getListActivityQueryKey,
  getListApplicationsQueryKey,
  undoMailMove,
  useGetDecisionWhy,
  useListActivity,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";

const when = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" });

/** Undoes a stage move a mail made (undoMailMove). The version is read first, so a change made
 * since gets 409 and nothing is overwritten. */
function UndoMove({ item }: { item: ActivityItemOut }) {
  const queryClient = useQueryClient();
  const undo = useMutation({
    mutationFn: async () => {
      const now = await getApplication(item.application_id ?? "");
      return undoMailMove(item.event_id ?? "", { headers: { "If-Match": `"${now.version}"` } });
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: getListActivityQueryKey() });
      void queryClient.invalidateQueries({ queryKey: getListApplicationsQueryKey() });
    },
  });
  return (
    <>
      <SecondaryButton busy={undo.isPending} onClick={() => undo.mutate()}>
        Undo
      </SecondaryButton>
      {undo.isError && <span role="alert">Could not undo. The stage changed since.</span>}
    </>
  );
}

/** Why CareerOS decided on its own (CO-FND-05): the words the rules kept, read only when opened. */
function WhyDecision({ id }: { id: string }) {
  const why = useGetDecisionWhy(id);
  if (why.isPending) return <p className="text-muted">Loading why…</p>;
  if (why.isError) return <p role="alert">Could not load why. Try again later.</p>;
  return (
    <div className="flex flex-col gap-1">
      <p>{why.data.text}</p>
      {why.data.reasons.length > 0 && (
        <ul className="list-disc pl-5">
          {why.data.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
      <p className="text-muted">Rules {why.data.rules_version}</p>
    </div>
  );
}

function Why({ item }: { item: ActivityItemOut }) {
  const [open, setOpen] = useState(false);
  if (!item.decision_id)
    return (
      <Link to={item.proof} className="font-medium text-primary underline">
        Why
      </Link>
    );
  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="font-medium text-primary underline"
      >
        Why?
      </button>
      {open && (
        <div className="basis-full">
          <WhyDecision id={item.decision_id} />
        </div>
      )}
    </>
  );
}

/** What CareerOS did on its own (book product/requirements.md CO-UX-01, CO-TRK-06). */
export function ActivityFeed() {
  const feed = useListActivity();
  if (feed.isPending) return <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;
  if (feed.isError)
    return (
      <LoadError what="What CareerOS did" error={feed.error} onRetry={() => void feed.refetch()} />
    );
  if (feed.data.items.length === 0)
    return <p className="text-muted">CareerOS has not done anything on its own yet.</p>;
  return (
    <ul aria-label="What CareerOS did" className="flex flex-col gap-3">
      {feed.data.items.map((item) => (
        <li
          key={`${item.kind}-${item.job_id}-${item.at}`}
          className="flex flex-wrap items-center gap-3 rounded-card border border-line px-4 py-3"
        >
          <time dateTime={item.at} className="text-muted">
            {when.format(new Date(item.at))}
          </time>
          <span className="flex-1">{item.text}</span>
          {item.undo === "undo_move" && <UndoMove item={item} />}
          {item.undo === "cannot_undo" && <span className="text-muted">Cannot be undone</span>}
          <Why item={item} />
        </li>
      ))}
    </ul>
  );
}
