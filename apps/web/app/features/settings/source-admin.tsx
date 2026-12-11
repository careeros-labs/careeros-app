import {
  ApiError,
  type SourceHealth,
  type SourceIn,
  getListSourcesQueryKey,
  useAddSource,
  useCheckSource,
  useUpdateSource,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";

// Admin-only board tools. The API checks the role on every call; hiding them is only for comfort.

type Tier = SourceHealth["tier"];
const TIERS: [Tier, string][] = [
  ["hot", "Every 15 minutes"],
  ["normal", "Every 8 hours"],
  ["cold", "Once a week"],
];
const field = "min-h-11 rounded-full border border-line-strong bg-surface px-3";
const CANNOT_READ =
  "CareerOS cannot read that link yet. Use a public Greenhouse, Lever, Ashby, Workday, Workable, Recruitee or SmartRecruiters board link.";

function useReloadSources() {
  const queryClient = useQueryClient();
  return () => void queryClient.invalidateQueries({ queryKey: getListSourcesQueryKey() });
}

function codeOf(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null;
}

export function AddBoardForm() {
  const reload = useReloadSources();
  const [form, setForm] = useState<SourceIn>({ company: "", url: "", tier: "normal" });
  const add = useAddSource({ mutation: { onSuccess: reload } });
  const titleId = useId();
  const set = (key: keyof SourceIn) => (event: { target: { value: string } }) =>
    setForm({ ...form, [key]: event.target.value });

  return (
    <form
      aria-labelledby={titleId}
      className="flex flex-col items-start gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        add.mutate({ data: form });
      }}
    >
      <h3 id={titleId} className="font-semibold">
        Add a job board
      </h3>
      <div className="flex flex-wrap items-center gap-3">
        <label className="inline-flex items-center gap-2">
          Company
          <input required value={form.company} onChange={set("company")} className={field} />
        </label>
        <label className="inline-flex items-center gap-2">
          Board link
          <input
            required
            type="url"
            placeholder="https://jobs.lever.co/…"
            value={form.url}
            onChange={set("url")}
            className={field}
          />
        </label>
        <label className="inline-flex items-center gap-2">
          How often
          <select value={form.tier} onChange={set("tier")} className={field}>
            {TIERS.map(([tier, words]) => (
              <option key={tier} value={tier}>
                {words}
              </option>
            ))}
          </select>
        </label>
        <PrimaryButton type="submit" disabled={add.isPending}>
          {add.isPending ? "Adding…" : "Add board"}
        </PrimaryButton>
      </div>
      {add.isError && (
        <p role="alert" className="text-small text-danger">
          {codeOf(add.error) === "validation_failed"
            ? CANNOT_READ
            : "Could not add the board. Try again."}
        </p>
      )}
      <output>{add.isSuccess && `${add.data.company} (${add.data.reader}) is in the list.`}</output>
    </form>
  );
}

const CHECK_WORDS: Record<string, string> = {
  rate_limited: "Checked a moment ago, or the site asked us to wait. Try again later.",
  board_paused: "This board is paused. Resume it first.",
};

type BoardActionsProps = {
  source: SourceHealth;
  // last_checked_at when Check now was clicked; the read is done once it changes.
  checkedFrom: string | null | undefined;
  onChecked: (id: string, lastCheckedAt: string | null) => void;
};

export function BoardActions({ source, checkedFrom, onChecked }: BoardActionsProps) {
  const reload = useReloadSources();
  const check = useCheckSource({
    mutation: {
      onSuccess: (sent) => {
        onChecked(sent.id, sent.last_checked_at);
        reload();
      },
    },
  });
  const update = useUpdateSource({ mutation: { onSuccess: reload } });
  const change = (data: Parameters<typeof update.mutate>[0]["data"]) =>
    update.mutate({ sourceId: source.id, data });
  const paused = source.status === "paused";

  let result = "";
  if (checkedFrom !== undefined) {
    if (source.last_checked_at === checkedFrom) result = "Checking… the result shows here soon.";
    else if (source.status === "ok") result = `Read finished: ${source.jobs} jobs.`;
    else result = `Read failed: ${source.last_error ?? "the last read failed"}`;
  }

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        {!paused && (
          <SecondaryButton
            aria-label={`Check now for ${source.company}`}
            disabled={check.isPending}
            onClick={() => check.mutate({ sourceId: source.id })}
          >
            Check now
          </SecondaryButton>
        )}
        <SecondaryButton
          aria-label={`${paused ? "Resume" : "Pause"} ${source.company}`}
          disabled={update.isPending}
          onClick={() => change({ status: paused ? "active" : "paused" })}
        >
          {paused ? "Resume" : "Pause"}
        </SecondaryButton>
        <select
          aria-label={`How often to read ${source.company}`}
          value={source.tier}
          disabled={update.isPending}
          onChange={(event) => {
            const tier = TIERS.find(([t]) => t === event.target.value)?.[0];
            if (tier) change({ tier });
          }}
          className={field}
        >
          {TIERS.map(([tier, words]) => (
            <option key={tier} value={tier}>
              {words}
            </option>
          ))}
        </select>
      </div>
      {(check.isError || update.isError) && (
        <p role="alert" className="text-small text-danger">
          {CHECK_WORDS[codeOf(check.error ?? update.error) ?? ""] ??
            "That did not work. Try again."}
        </p>
      )}
      <output className="text-small">{result}</output>
    </div>
  );
}
