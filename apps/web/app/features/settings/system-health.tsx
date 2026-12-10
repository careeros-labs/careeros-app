import { useGetSystemHealth } from "@careeros/api-client";
import { CircleCheck, TriangleAlert } from "lucide-react";

const at = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
// The worker writes every 15 s and the scheduler every 10 s, so 2 minutes of silence is a problem.
const QUIET_MS = 2 * 60_000;

// `now` is when the answer arrived, so the words stay steady between refreshes.
function Alive({ seen, now }: { seen: string | null; now: number }) {
  if (!seen) return <span className="text-warn">Never seen. It is not running.</span>;
  const when = at.format(new Date(seen));
  if (now - Date.parse(seen) > QUIET_MS) {
    return (
      <span className="inline-flex items-center gap-1 text-warn">
        <TriangleAlert aria-hidden="true" size={16} />
        Last seen {when}. It may have stopped.
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-ok">
      <CircleCheck aria-hidden="true" size={16} />
      Running (last seen {when}).
    </span>
  );
}

/** Admin only, read-only: is the background work (reading boards, sending alerts) alive? */
export function SystemHealthSection() {
  const health = useGetSystemHealth({ query: { refetchInterval: 30_000 } });
  let body;
  if (health.isPending) body = <p className="text-muted">Loading system health…</p>;
  else if (health.isError) {
    body = (
      <p role="alert">
        System health could not be loaded.{" "}
        <button type="button" onClick={() => void health.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else {
    const h = health.data;
    body = (
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt className="font-medium">Worker</dt>
        <dd>
          <Alive seen={h.worker_seen_at} now={health.dataUpdatedAt} />
        </dd>
        <dt className="font-medium">Scheduler</dt>
        <dd>
          <Alive seen={h.scheduler_seen_at} now={health.dataUpdatedAt} />
        </dd>
        <dt className="font-medium">Tasks</dt>
        <dd>
          {h.tasks_waiting} waiting
          {h.oldest_waiting_at && ` (the oldest since ${at.format(new Date(h.oldest_waiting_at))})`}
        </dd>
        <dt className="font-medium">Gave up</dt>
        <dd className={h.tasks_failed ? "text-warn" : undefined}>{h.tasks_failed} failed</dd>
      </dl>
    );
  }
  return (
    <section aria-labelledby="system-heading" className="flex flex-col gap-2">
      <h2 id="system-heading" className="text-h2 font-semibold">
        System health
      </h2>
      <p className="text-muted">
        Team only. The worker reads job boards; the scheduler decides when. Each board&apos;s last
        check is in Job sources.
      </p>
      {body}
    </section>
  );
}
