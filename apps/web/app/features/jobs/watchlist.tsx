import {
  ApiError,
  WatchInKind,
  getListWatchesQueryKey,
  getSearchJobsQueryKey,
  useCreateWatch,
  useDeleteWatch,
  useListWatches,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";

const KIND_LABELS: Record<WatchInKind, string> = { company: "Company", skill: "Skill" };
const field = "min-h-11 rounded-full border border-line-strong bg-surface px-3 font-normal";

/** Companies and skills you watch: matching jobs say "Watching" and can be the only ones shown. */
export function Watchlist() {
  const queryClient = useQueryClient();
  const watches = useListWatches();
  const create = useCreateWatch();
  const remove = useDeleteWatch();
  const [kind, setKind] = useState<WatchInKind>(WatchInKind.company);
  const [value, setValue] = useState("");
  const [status, setStatus] = useState("");

  // Job lists show the "Watching" chips, so they load again too.
  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: getListWatchesQueryKey() }),
      queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey().slice(0, 1) }),
    ]);

  async function add() {
    const name = value.trim();
    if (!name) return setStatus("Type a company or skill first.");
    try {
      const watch = await create.mutateAsync({ data: { kind, value: name } });
      setValue("");
      setStatus(`Watching ${watch.value}.`);
      await refresh();
    } catch (error) {
      const full = error instanceof ApiError && error.code === "validation_failed";
      setStatus(full ? "You watch 50 names. Remove one first." : "Could not add. Try again.");
    }
  }

  async function stop(id: string, name: string) {
    try {
      await remove.mutateAsync({ watchId: id });
      setStatus(`Stopped watching ${name}.`);
    } catch {
      setStatus("Could not remove. Try again.");
    }
    await refresh();
  }

  let list;
  if (watches.isPending) list = <p className="text-muted">Loading your watchlist…</p>;
  else if (watches.isError) {
    list = (
      <LoadError
        what="Your watchlist"
        error={watches.error}
        onRetry={() => void watches.refetch()}
      />
    );
  } else if (watches.data.items.length === 0) {
    list = <p className="text-muted">You watch nothing yet.</p>;
  } else {
    list = (
      <ul aria-label="Watching" className="flex flex-col gap-2">
        {watches.data.items.map((watch) => (
          <li key={watch.id} className="flex items-center justify-between gap-3">
            <span>
              <bdi className="font-medium">{watch.value}</bdi>{" "}
              <span className="text-small text-muted">{KIND_LABELS[watch.kind]}</span>
            </span>
            <SecondaryButton
              aria-label={`Remove ${watch.value}`}
              onClick={() => void stop(watch.id, watch.value)}
            >
              Remove
            </SecondaryButton>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <section
      id="watchlist"
      aria-labelledby="watchlist-heading"
      className="mt-10 flex max-w-3xl flex-col gap-3"
    >
      <h2 id="watchlist-heading" className="text-h2 font-semibold">
        Watchlist
      </h2>
      <p className="text-muted">
        Jobs at a company or with a skill you watch say “Watching” on Jobs. Use “Only watched” there
        to see just them.
      </p>
      {list}
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void add();
        }}
      >
        <label className="flex flex-col gap-1 font-medium">
          Kind
          <select
            value={kind}
            onChange={(e) => setKind(e.target.value as WatchInKind)}
            className={field}
          >
            {Object.values(WatchInKind).map((k) => (
              <option key={k} value={k}>
                {KIND_LABELS[k]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex grow flex-col gap-1 font-medium">
          Company or skill
          <input
            value={value}
            maxLength={100}
            onChange={(e) => setValue(e.target.value)}
            className={field}
          />
        </label>
        <SecondaryButton type="submit">Watch</SecondaryButton>
      </form>
      <output className="text-small text-muted">{status}</output>
    </section>
  );
}
