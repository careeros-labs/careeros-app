import {
  type SavedSearchOut,
  getListSavedSearchesQueryKey,
  updateSavedSearch,
  useListSavedSearches,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";

/** What "Go quiet" changed: the searches to turn back on (with their Fast lane, which turning
 * alerts off ends) and how many stayed on because their change failed. Kept by the offer card, so
 * the way back survives an Undo of the Accept. */
export type QuietState = { quieted: Pick<SavedSearchOut, "id" | "fast_lane">[]; failed: number };

const searches = (n: number) => `${n} saved ${n === 1 ? "search" : "searches"}`;

/** After a job: one click turns off email alerts for the saved searches that send them; "Turn
 * alerts back on" puts back exactly those. Nothing happens without a click. */
export function GoQuiet({
  state,
  onChange,
}: {
  state: QuietState | null;
  onChange: (next: QuietState | null) => void;
}) {
  const queryClient = useQueryClient();
  const list = useListSavedSearches();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(false);

  async function run(change: () => Promise<void>) {
    setBusy(true);
    setProblem(false);
    try {
      await change();
    } catch {
      setProblem(true);
    } finally {
      setBusy(false);
      await queryClient.invalidateQueries({ queryKey: getListSavedSearchesQueryKey() });
    }
  }

  function goQuiet(loud: SavedSearchOut[]) {
    void run(async () => {
      const results = await Promise.allSettled(
        loud.map((s) => updateSavedSearch(s.id, { notify: false })),
      );
      // The way back must reach every search that did change, even when another one failed.
      const done = loud.filter((_, i) => results[i]?.status === "fulfilled");
      if (!done.length) throw new Error("no alert was turned off");
      onChange({
        quieted: done.map(({ id, fast_lane }) => ({ id, fast_lane })),
        failed: loud.length - done.length,
      });
    });
  }

  function backOn(quiet: QuietState) {
    void run(async () => {
      await Promise.all(
        quiet.quieted.map((s) =>
          updateSavedSearch(
            s.id,
            s.fast_lane ? { notify: true, fast_lane: true } : { notify: true },
          ),
        ),
      );
      onChange(null);
    });
  }

  if (state) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-small">
        <output>
          Alerts are off for {searches(state.quieted.length)}. You can still look any time.
          {state.failed > 0 && (
            <>
              {" "}
              Alerts stayed on for {searches(state.failed)}. Turn them off in{" "}
              <Link to="/saved-searches" className="underline">
                Saved searches
              </Link>
              .
            </>
          )}
        </output>
        <SecondaryButton disabled={busy} onClick={() => backOn(state)}>
          Turn alerts back on
        </SecondaryButton>
        {problem && <p role="alert">The alerts could not be turned back on. Try again.</p>}
      </div>
    );
  }
  const loud = (list.data ?? []).filter((s) => s.notify);
  if (loud.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-small">
      <p>
        You have a job now. Go quiet? Email alerts for your {searches(loud.length)} turn off; you
        can still look any time.
      </p>
      <SecondaryButton disabled={busy} onClick={() => goQuiet(loud)}>
        Go quiet
      </SecondaryButton>
      {problem && <p role="alert">The alerts could not be turned off. Try again.</p>}
    </div>
  );
}
