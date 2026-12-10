import {
  ApiError,
  type PrepareOut,
  type SelectedPreviewOut,
  previewSelectedRuns,
  usePrepareSelectedRuns,
  useUndoPreparedBatch,
} from "@careeros/api-client";
import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { readPicked, writePicked } from "./compare";

const KEY = "prepare";
// The server's batch cap (CO-APP-06); it refuses more.
const MAX_BATCH = 10;

const WILL: Record<SelectedPreviewOut["items"][number]["will"], string> = {
  prepare: "Will be prepared",
  needs_you: "Will be prepared, needs you",
  skip: "Skipped",
  wait: "Waits for another day",
};

/** "Prepare" on one job in the list; the picks live in the address, like Compare. */
export function PrepareToggle({ id, title }: { id: string; title: string }) {
  const [url, setUrl] = useSearchParams();
  const picked = readPicked(url, KEY, MAX_BATCH);
  const on = picked.includes(id);
  if (!on && picked.length >= MAX_BATCH) {
    return <span className="text-small text-muted">{MAX_BATCH} jobs picked to prepare</span>;
  }
  return (
    <div className="text-small">
      <Checkbox
        label={`Prepare ${title}`}
        checked={on}
        onChange={(next) =>
          setUrl(
            (current) => {
              const now = readPicked(current, KEY, MAX_BATCH);
              return writePicked(next ? [...now, id] : now.filter((p) => p !== id), current, KEY);
            },
            { replace: true },
          )
        }
      />
    </div>
  );
}

/** Once a job is picked: how many, then a preview of each, a typed count, and Undo. */
export function PrepareBar() {
  const [url, setUrl] = useSearchParams();
  const picked = readPicked(url, KEY, MAX_BATCH);
  const [open, setOpen] = useState(false);
  if (picked.length === 0) return null;
  return (
    <div className="flex flex-col gap-2 rounded-card bg-soft px-4 py-2">
      <div className="flex flex-wrap items-center gap-3">
        <output>
          {picked.length} {picked.length === 1 ? "job" : "jobs"} picked to prepare
        </output>
        {!open && (
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex min-h-11 items-center font-medium text-primary underline"
          >
            Review and prepare
          </button>
        )}
        <button
          type="button"
          onClick={() => {
            setOpen(false);
            setUrl(writePicked([], url, KEY));
          }}
          className="inline-flex min-h-11 items-center font-medium underline"
        >
          Clear picks
        </button>
      </div>
      {open && <PreparePanel key={picked.join(",")} jobIds={picked} />}
    </div>
  );
}

function PreparePanel({ jobIds }: { jobIds: string[] }) {
  const id = useId();
  const [typed, setTyped] = useState("");
  // One key per batch: a second click sends the same key, so nothing is made twice.
  const [key] = useState(() => crypto.randomUUID());
  const [done, setDone] = useState<PrepareOut | null>(null);
  // The preview only reads (it makes nothing), so it loads like any other read.
  const plan = useQuery({
    queryKey: ["previewSelectedRuns", ...jobIds],
    queryFn: ({ signal }) => previewSelectedRuns({ job_ids: jobIds }, { signal }),
  });
  const [changed, setChanged] = useState(false);
  const prepare = usePrepareSelectedRuns({
    request: { headers: { "Idempotency-Key": key } },
    mutation: {
      // A new try starts clean: an old "list changed" line never outlives it.
      onMutate: () => setChanged(false),
      onSuccess: setDone,
      // The list changed since the preview (applied elsewhere, the cap filled): check again.
      onError: (error) => {
        if (error instanceof ApiError && error.code === "count_mismatch") {
          setChanged(true);
          setTyped("");
          void plan.refetch();
        }
      },
    },
  });
  const undo = useUndoPreparedBatch({ mutation: { onSuccess: setDone } });
  const data = plan.data;
  return (
    <section aria-labelledby={`${id}-h`} className="flex flex-col gap-2">
      <h2 id={`${id}-h`} className="font-semibold">
        Prepare these jobs
      </h2>
      {plan.isPending && <p className="text-muted">Checking each job…</p>}
      {plan.isError && (
        <p role="alert" className="text-danger">
          Could not check these jobs. Try again.
        </p>
      )}
      {data && (
        <>
          <ul className="flex flex-col gap-1 text-small">
            {data.items.map((item) => (
              <li key={item.job.id}>
                <span className="font-medium">
                  <bdi>{item.job.title}</bdi>: {WILL[item.will]}.
                </span>{" "}
                <span className="text-muted">{item.reason}</span>
              </li>
            ))}
          </ul>
          <p>{data.message}</p>
          {(data.still_looking_due || data.legal_reconfirm_due) && (
            <Link
              to="/autopilot"
              className="inline-flex min-h-11 items-center font-medium text-primary underline"
            >
              Answer it in Autopilot
            </Link>
          )}
          {done ? (
            <div className="flex flex-wrap items-center gap-3">
              <output>{done.message}</output>
              <Link
                to="/autopilot"
                className="inline-flex min-h-11 items-center font-medium text-primary underline"
              >
                Open your review list
              </Link>
              {!undo.isSuccess && (
                <SecondaryButton
                  busy={undo.isPending}
                  onClick={() => undo.mutate({ batchKey: key })}
                >
                  Undo
                </SecondaryButton>
              )}
            </div>
          ) : (
            data.stopped === null &&
            data.to_type > 0 && (
              <form
                className="flex flex-wrap items-end gap-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  prepare.mutate({ data: { job_ids: jobIds, typed_count: Number(typed) } });
                }}
              >
                <label className="flex flex-col text-small">
                  {`Type ${data.to_type} to prepare ${data.to_type}`}
                  <input
                    inputMode="numeric"
                    value={typed}
                    onChange={(event) => setTyped(event.target.value.trim())}
                    className="min-h-11 w-24 rounded-full border border-line-strong bg-surface px-3"
                  />
                </label>
                <PrimaryButton
                  type="submit"
                  disabled={typed !== String(data.to_type)}
                  busy={prepare.isPending}
                >
                  {`Prepare ${data.to_type}`}
                </PrimaryButton>
              </form>
            )
          )}
          {changed ? (
            <p role="alert">The list changed since you checked it. Check it again.</p>
          ) : (
            (prepare.isError || undo.isError) && (
              <p role="alert" className="text-danger">
                Could not save that. Nothing was sent. Try again.
              </p>
            )
          )}
        </>
      )}
    </section>
  );
}
