import { createApplication, getSearchJobsQueryKey, passJob } from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { MAX_COMPARE, MIN_COMPARE, compareHref } from "./compare";

const jobs = (n: number) => `${n} ${n === 1 ? "job" : "jobs"}`;

/** What a bulk action did, in plain words: all of it, or how many were kept. */
function said(done: number, of: number, all: string, verb: string, participle: string): string {
  return done === of
    ? all
    : `${verb} ${done} of ${jobs(of)}. The others could not be ${participle}. Try again.`;
}

/** Jobs v3: the bar under the table once rows are picked. Nothing here is ever sent to anyone:
 * Save keeps them in Applications, Hide passes them, Compare opens them side by side. */
export function BulkBar({ picked, onClear }: { picked: string[]; onClear: () => void }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [note, setNote] = useState<string | null>(null);
  const each = (run: (id: string) => Promise<unknown>) =>
    Promise.allSettled(picked.map(run)).then(
      (all) => all.filter((r) => r.status === "fulfilled").length,
    );
  const done = (text: string, ok: number) => {
    setNote(text);
    if (ok === picked.length) onClear();
    return queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey() });
  };
  const save = useMutation({
    mutationFn: () => each((id) => createApplication({ job_id: id })),
    onSuccess: (ok) =>
      done(
        said(ok, picked.length, `Saved ${jobs(picked.length)} to Applications.`, "Saved", "saved"),
        ok,
      ),
  });
  const hide = useMutation({
    mutationFn: () => each((id) => passJob(id, {})),
    onSuccess: (ok) =>
      done(
        said(
          ok,
          picked.length,
          `Hid ${jobs(picked.length)}. Find them in Passed jobs.`,
          "Hid",
          "hidden",
        ),
        ok,
      ),
  });
  const n = picked.length;
  const comparable = n >= MIN_COMPARE && n <= MAX_COMPARE;
  if (n === 0 && !note) return null;
  return (
    <section
      aria-label="Picked jobs"
      className="flex flex-wrap items-center gap-2 rounded-card border border-line bg-surface px-4 py-2 shadow-sm"
    >
      {n > 0 && (
        <span className="font-semibold">{n === 1 ? "1 job selected" : `${n} jobs selected`}</span>
      )}
      {n > 0 && (
        <>
          <PrimaryButton busy={save.isPending} onClick={() => save.mutate()}>
            Save
          </PrimaryButton>
          <SecondaryButton
            disabled={!comparable}
            onClick={() => void navigate(compareHref(picked))}
          >
            Compare
          </SecondaryButton>
          <SecondaryButton busy={hide.isPending} onClick={() => hide.mutate()}>
            Hide
          </SecondaryButton>
          <SecondaryButton onClick={onClear}>Clear</SecondaryButton>
        </>
      )}
      <output className="basis-full text-small empty:hidden">{note}</output>
    </section>
  );
}
