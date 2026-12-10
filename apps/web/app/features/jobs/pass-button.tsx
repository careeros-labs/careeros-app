import {
  type JobCard,
  getGetJobQueryKey,
  getGetTodayQueryKey,
  getListPassedJobsQueryKey,
  getSearchJobsQueryKey,
  usePassJob,
  useUnpassJob,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useRef, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { PASS_REASON_LABELS, type PassReason } from "../../lib/job-labels";

const UNDO_MS = 10_000;
// Object.entries widens the keys to string; PASS_REASON_LABELS has exactly the PassReason keys.
const REASONS = Object.entries(PASS_REASON_LABELS) as [PassReason, string][];

// Stable, so React calls it once when the picker opens, not on every render.
function focusFirstButton(group: HTMLElement | null) {
  group?.querySelector("button")?.focus();
}

/** Pass = "not for me". A small optional reason picker, then "Passed" with Undo. Lists drop the job
 * after 10 seconds, so Undo is right there first. */
export function PassButton({ job }: { job: Pick<JobCard, "id" | "title" | "passed"> }) {
  const queryClient = useQueryClient();
  const [picking, setPicking] = useState(false);
  // What this screen did last, until the lists are asked again.
  const [mine, setMine] = useState<{ reason: PassReason | null } | "undone" | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  // The next Pass or Undo button takes focus, so the keyboard never falls back to the page top.
  const focusNext = useRef(false);

  const refresh = () =>
    Promise.all(
      [
        getSearchJobsQueryKey(),
        getGetTodayQueryKey(),
        getListPassedJobsQueryKey(),
        getGetJobQueryKey(job.id),
      ].map((queryKey) => queryClient.invalidateQueries({ queryKey })),
    );
  const pass = usePassJob({
    mutation: {
      onSuccess: (_, { data }) => {
        focusNext.current = true;
        setPicking(false);
        setMine({ reason: data.reason ?? null });
        timer.current = setTimeout(() => void refresh(), UNDO_MS);
      },
    },
  });
  const undo = useUnpassJob({
    mutation: {
      onSuccess: () => {
        clearTimeout(timer.current);
        focusNext.current = true;
        setMine("undone");
        return refresh();
      },
    },
  });
  const takeFocus = (button: HTMLButtonElement | null) => {
    if (button && focusNext.current) {
      button.focus();
      focusNext.current = false;
    }
  };

  const passed = mine === null ? (job.passed ?? null) : mine === "undone" ? null : mine;
  if (passed) {
    const reason = passed.reason ? ` · ${PASS_REASON_LABELS[passed.reason]}` : "";
    return (
      <span className="inline-flex flex-wrap items-center gap-2">
        <output className="font-medium">Passed{reason}</output>
        <button
          type="button"
          ref={takeFocus}
          aria-label={`Undo pass on ${job.title}`}
          disabled={undo.isPending}
          onClick={() => undo.mutate({ jobId: job.id })}
          className="min-h-8 font-medium text-primary underline"
        >
          Undo
        </button>
        {undo.isError && (
          <span role="alert" className="text-danger">
            Could not undo. Try again.
          </span>
        )}
      </span>
    );
  }

  if (picking) {
    const cancel = () => {
      focusNext.current = true;
      setPicking(false);
    };
    // Escape on any choice closes the picker; the buttons get it because they hold the focus.
    const onKeyDown = (event: KeyboardEvent) => event.key === "Escape" && cancel();
    const choose = (reason: PassReason | null) =>
      pass.mutate({ jobId: job.id, data: reason ? { reason } : {} });
    return (
      <fieldset
        aria-label={`Why is ${job.title} not for you?`}
        ref={focusFirstButton}
        className="flex basis-full flex-wrap items-center gap-1.5"
      >
        <legend className="float-left mr-1 text-small text-muted">Why not? (optional)</legend>
        {REASONS.map(([reason, label]) => (
          <SecondaryButton
            key={reason}
            disabled={pass.isPending}
            onKeyDown={onKeyDown}
            onClick={() => choose(reason)}
          >
            {label}
          </SecondaryButton>
        ))}
        <SecondaryButton
          disabled={pass.isPending}
          onKeyDown={onKeyDown}
          onClick={() => choose(null)}
        >
          Just pass
        </SecondaryButton>
        <button
          type="button"
          onKeyDown={onKeyDown}
          onClick={cancel}
          className="min-h-8 font-medium underline"
        >
          Cancel
        </button>
        {pass.isError && (
          <span role="alert" className="text-danger">
            Could not pass. Try again.
          </span>
        )}
      </fieldset>
    );
  }

  return (
    <SecondaryButton
      ref={takeFocus}
      aria-label={`Pass ${job.title}`}
      onClick={() => setPicking(true)}
    >
      Pass
    </SecondaryButton>
  );
}
