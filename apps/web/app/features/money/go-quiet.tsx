import {
  type SavedSearchOut,
  getListSavedSearchesQueryKey,
  updateSavedSearch,
  useListSavedSearches,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";

type Quieted = Pick<SavedSearchOut, "id" | "fast_lane">[];

/** After a job: one click turns off email alerts for the saved searches that send them; Undo puts
 * back exactly those (with their Fast lane, which turning alerts off ends). Nothing without a click. */
export function GoQuiet() {
  const queryClient = useQueryClient();
  const searches = useListSavedSearches();
  const [quieted, setQuieted] = useState<Quieted | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(false);

  async function run(change: () => Promise<unknown>) {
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
      // Undo must reach every search that did change, even when another one failed.
      const done = loud.filter((_, i) => results[i]?.status === "fulfilled");
      if (done.length) setQuieted(done.map(({ id, fast_lane }) => ({ id, fast_lane })));
      if (done.length < loud.length) throw new Error("some alerts stayed on");
    });
  }

  function undo(those: Quieted) {
    void run(async () => {
      await Promise.all(
        those.map((s) =>
          updateSavedSearch(
            s.id,
            s.fast_lane ? { notify: true, fast_lane: true } : { notify: true },
          ),
        ),
      );
      setQuieted(null);
    });
  }

  if (quieted) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-small">
        <output>
          Alerts are off for {quieted.length} saved {quieted.length === 1 ? "search" : "searches"}.
          You can still look any time.
        </output>
        <SecondaryButton disabled={busy} onClick={() => undo(quieted)}>
          Turn alerts back on
        </SecondaryButton>
        {problem && <p role="alert">That did not work. Try again.</p>}
      </div>
    );
  }
  const loud = (searches.data ?? []).filter((s) => s.notify);
  if (loud.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-small">
      <p>
        You have a job now. Go quiet? Email alerts for your {loud.length} saved{" "}
        {loud.length === 1 ? "search" : "searches"} turn off; you can still look any time.
      </p>
      <SecondaryButton disabled={busy} onClick={() => goQuiet(loud)}>
        Go quiet
      </SecondaryButton>
      {problem && <p role="alert">That did not work. Try again.</p>}
    </div>
  );
}
