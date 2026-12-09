import {
  type FollowUpWaits,
  getGetFollowUpSettingsQueryKey,
  getListFollowUpsQueryKey,
  useGetFollowUpSettings,
  usePutFollowUpSettings,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";

const OUT_OF_RANGE = "Use 1 to 60 days for a follow-up and 7 to 90 for “no reply?”.";
const inRange = (text: string, low: number, high: number) =>
  /^\d+$/.test(text) && Number(text) >= low && Number(text) <= high;

function WaitsForm({ initial }: { initial: FollowUpWaits }) {
  const queryClient = useQueryClient();
  const [texts, setTexts] = useState({
    follow_up_days: String(initial.follow_up_days ?? ""),
    ghost_days: String(initial.ghost_days ?? ""),
  });
  const [problem, setProblem] = useState("");
  const problemId = useId();
  const save = usePutFollowUpSettings({
    mutation: {
      onSuccess: (waits) => {
        queryClient.setQueryData(getGetFollowUpSettingsQueryKey(), waits);
        return queryClient.invalidateQueries({ queryKey: getListFollowUpsQueryKey() });
      },
    },
  });

  function submit() {
    save.reset();
    if (!inRange(texts.follow_up_days, 1, 60) || !inRange(texts.ghost_days, 7, 90)) {
      return setProblem(OUT_OF_RANGE);
    }
    setProblem("");
    save.mutate({
      data: { follow_up_days: Number(texts.follow_up_days), ghost_days: Number(texts.ghost_days) },
    });
  }

  const field = (key: keyof typeof texts, label: string) => (
    <label className="inline-flex items-center gap-2">
      {label}
      <input
        type="text"
        inputMode="numeric"
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? problemId : undefined}
        value={texts[key]}
        onChange={(event) => setTexts({ ...texts, [key]: event.target.value })}
        className="min-h-9 w-16 rounded-full border border-line-strong bg-surface px-3"
      />
    </label>
  );

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        {field("follow_up_days", "Days before a follow-up")}
        {field("ghost_days", "Days before “no reply?”")}
        <SecondaryButton disabled={save.isPending} onClick={submit}>
          Save
        </SecondaryButton>
      </div>
      {problem && (
        <p id={problemId} className="text-small text-danger">
          {problem}
        </p>
      )}
      <output>
        {save.isSuccess && "Saved."}
        {save.isError && "Could not save. Try again."}
      </output>
    </>
  );
}

/** How many quiet days before a follow-up is due, and before "no reply?" is suggested. */
export function FollowUpSettings() {
  const waits = useGetFollowUpSettings();
  return (
    <section aria-labelledby="follow-ups-heading" className="flex flex-col items-start gap-2">
      <h2 id="follow-ups-heading" className="text-h2 font-semibold">
        Follow-ups
      </h2>
      <p className="text-muted">
        How many quiet days, counted on the calendar, before Applications says it is time to follow
        up, and before it asks whether no reply is coming. It only suggests; nothing moves on its
        own.
      </p>
      {waits.isPending ? (
        <p className="text-muted">Loading…</p>
      ) : waits.isError ? (
        <p role="alert">
          Follow-up settings could not be loaded.{" "}
          <button type="button" onClick={() => void waits.refetch()} className="underline">
            Try again
          </button>
        </p>
      ) : (
        <WaitsForm initial={waits.data} />
      )}
    </section>
  );
}
