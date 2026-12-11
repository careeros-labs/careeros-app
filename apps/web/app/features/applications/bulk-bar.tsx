import {
  type ApplicationOut,
  type BulkResult,
  type BulkUpdateIn,
  bulkUpdateApplications,
  getListApplicationsQueryKey,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { STAGE_LABELS } from "../../lib/stages";
import { STAGES, knownStage } from "./stage-groups";
import { cacheApplication, reloadTracker } from "./stage-select";

const UNDO_MS = 10_000;

type Done = { request: BulkUpdateIn; results: BulkResult[]; before: ApplicationOut[] };
type Changed = { id: string; application: ApplicationOut };

function changedRows(results: BulkResult[]): Changed[] {
  return results.flatMap((r) =>
    r.outcome === "changed" && r.application ? [{ id: r.id, application: r.application }] : [],
  );
}

/** The calls that put the changed rows back, with the versions the change gave them. */
export function undoRequests({ request, results, before }: Done): BulkUpdateIn[] {
  const changed = changedRows(results);
  if (changed.length === 0) return [];
  const items = (rows: Changed[]) =>
    rows.map((r) => ({ id: r.id, version: r.application.version }));
  const opposite = {
    add_tag: "remove_tag",
    remove_tag: "add_tag",
    archive: "unarchive",
    unarchive: "archive",
  } as const;
  if (request.action !== "set_stage") {
    return [{ action: opposite[request.action], tag: request.tag, items: items(changed) }];
  }
  // Each row goes back to its own earlier stage: one call per earlier stage.
  const groups = new Map<ApplicationOut["stage"], Changed[]>();
  for (const row of changed) {
    const stage = before.find((b) => b.id === row.id)?.stage;
    if (stage) groups.set(stage, [...(groups.get(stage) ?? []), row]);
  }
  return [...groups].map(([stage, rows]) => ({
    action: "set_stage" as const,
    stage,
    items: items(rows),
  }));
}

/** One plain sentence per outcome, for example "Moved 2 to Applied. 1 changed in another tab…". */
export function summary({ request, results }: Done): string {
  const count = (outcome: BulkResult["outcome"]) =>
    results.filter((r) => r.outcome === outcome).length;
  const n = count("changed");
  const done = {
    set_stage: `Moved ${n} to ${request.stage ? STAGE_LABELS[request.stage] : "a new stage"}.`,
    add_tag: `Tagged ${n} “${request.tag}”.`,
    remove_tag: `Took the tag “${request.tag}” off ${n}.`,
    archive: `Archived ${n}.`,
    unarchive: `Brought back ${n}.`,
  }[request.action];
  const notes = [
    [count("unchanged"), "was already so.", "were already so."],
    [
      count("conflict"),
      "changed in another tab or device: reload to see it.",
      "changed in another tab or device: reload to see them.",
    ],
    [count("not_found"), "is gone.", "are gone."],
    [count("too_many_tags"), "already has 20 tags.", "already have 20 tags."],
  ] as const;
  return [
    done,
    ...notes.flatMap(([k, one, many]) => (k > 0 ? [`${k} ${k === 1 ? one : many}`] : [])),
  ].join(" ");
}

type BulkBarProps = { selected: ApplicationOut[]; archived: boolean; onClear: () => void };

/** Change many applications at once. Each row keeps its own version check; Undo puts back what changed. */
export function BulkBar({ selected, archived, onClear }: BulkBarProps) {
  const queryClient = useQueryClient();
  const [stage, setStage] = useState("");
  const [tag, setTag] = useState("");
  const [done, setDone] = useState<Done | null>(null);
  const hideTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

  function settle(results: BulkResult[]) {
    const changed = changedRows(results);
    changed.forEach((r) => cacheApplication(queryClient, r.application));
    // Follow-ups and timelines change with the stage too.
    return Promise.all([
      queryClient.invalidateQueries({ queryKey: getListApplicationsQueryKey() }),
      ...changed.map((r) => reloadTracker(queryClient, r.id)),
    ]);
  }

  const change = useMutation({
    mutationFn: (request: BulkUpdateIn) => bulkUpdateApplications(request),
    onSuccess: (out, request) => {
      setDone({ request, results: out.results, before: selected });
      clearTimeout(hideTimer.current);
      hideTimer.current = setTimeout(() => setDone(null), UNDO_MS);
      onClear();
      return settle(out.results);
    },
  });
  const undo = useMutation({
    mutationFn: (requests: BulkUpdateIn[]) =>
      Promise.all(requests.map((r) => bulkUpdateApplications(r))),
    onSuccess: (answers) => {
      setDone(null);
      return settle(answers.flatMap((a) => a.results));
    },
  });

  const items = selected.map((a) => ({ id: a.id, version: a.version }));
  const send = (request: Omit<BulkUpdateIn, "items">) => {
    undo.reset();
    change.mutate({ ...request, items });
  };
  const chosenStage = knownStage(stage);
  const cleanTag = tag.trim().toLowerCase(); // the API keeps tags in lower case

  return (
    <section aria-label="Change many at once" className="mb-3 flex flex-col gap-2">
      {selected.length > 0 && (
        <div className="flex flex-wrap items-end gap-3 rounded-2xl bg-soft p-3">
          <p className="font-medium">{selected.length} selected</p>
          <label className="flex flex-col text-small">
            Move to
            <select
              value={stage}
              onChange={(event) => setStage(event.target.value)}
              className="min-h-11 rounded-full border border-line-strong bg-surface px-3 text-body"
            >
              <option value="">Choose a stage</option>
              {STAGES.map((s) => (
                <option key={s} value={s}>
                  {STAGE_LABELS[s]}
                </option>
              ))}
            </select>
          </label>
          <SecondaryButton
            disabled={!chosenStage || change.isPending}
            onClick={() => chosenStage && send({ action: "set_stage", stage: chosenStage })}
          >
            Move
          </SecondaryButton>
          <label className="flex flex-col text-small">
            Tag
            <input
              value={tag}
              maxLength={40}
              onChange={(event) => setTag(event.target.value)}
              className="min-h-11 rounded-full border border-line-strong bg-surface px-3 text-body"
            />
          </label>
          <SecondaryButton
            disabled={!cleanTag || change.isPending}
            onClick={() => send({ action: "add_tag", tag: cleanTag })}
          >
            Add tag
          </SecondaryButton>
          <SecondaryButton
            disabled={!cleanTag || change.isPending}
            onClick={() => send({ action: "remove_tag", tag: cleanTag })}
          >
            Remove tag
          </SecondaryButton>
          <SecondaryButton
            disabled={change.isPending}
            onClick={() => send({ action: archived ? "unarchive" : "archive" })}
          >
            {archived ? "Bring back" : "Archive"}
          </SecondaryButton>
          <SecondaryButton onClick={onClear}>Clear selection</SecondaryButton>
        </div>
      )}
      <output className="block">
        {done && !undo.isPending && (
          <span className="inline-flex flex-wrap items-center gap-3 rounded-2xl bg-ink px-4 py-2 text-page">
            {summary(done)}
            {undoRequests(done).length > 0 && (
              <button
                type="button"
                className="font-semibold underline"
                onClick={() => undo.mutate(undoRequests(done))}
              >
                Undo
              </button>
            )}
            {undo.isError && <span>Couldn't undo. Try again.</span>}
          </span>
        )}
      </output>
      {change.isError && (
        <p role="alert" className="text-danger">
          Could not change them. Nothing was changed. Try again.
        </p>
      )}
    </section>
  );
}
