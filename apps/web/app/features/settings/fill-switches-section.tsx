import {
  getGetFillSwitchesQueryKey,
  type FillSwitchesOutSwitches,
  useGetFillSwitches,
  useSetFillSwitches,
} from "@careeros/api-client";
import { isProfileKey, PROFILE_LABELS } from "@careeros/fill-core";
import { useQueryClient } from "@tanstack/react-query";
import { useId } from "react";

type Choice = FillSwitchesOutSwitches[string];

// The same words as the extension's own Fill settings (apps/extension/lib/fill-settings.ts).
const CHOICES: Record<Choice, string> = {
  fill: "Fill automatically",
  ask: "Always ask me",
  never: "Never fill",
};

/** CO-PROF-07: per profile field, whether the extension fills it, asks on the page, or never fills. */
export function FillSwitchesSection() {
  const id = useId();
  const queryClient = useQueryClient();
  const switches = useGetFillSwitches();
  const change = useSetFillSwitches({
    mutation: {
      onSuccess: (next) => queryClient.setQueryData(getGetFillSwitchesQueryKey(), next),
    },
  });

  let body;
  if (switches.isPending) body = <p className="text-muted">Loading…</p>;
  else if (switches.isError) {
    body = (
      <p role="alert">
        These settings could not be loaded.{" "}
        <button type="button" onClick={() => void switches.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else {
    const current = switches.data.switches;
    body = (
      <>
        <p className="text-muted">
          "Always ask me" shows the answer on the page as a button, so you decide each time.
          Passwords and legal questions are never filled, whatever you choose.
        </p>
        <ul className="grid gap-2 sm:grid-cols-2">
          {Object.keys(PROFILE_LABELS)
            .filter(isProfileKey)
            .map((key) => (
              <li key={key} className="flex items-center justify-between gap-3">
                <label htmlFor={`${id}-${key}`}>{PROFILE_LABELS[key]}</label>
                <select
                  id={`${id}-${key}`}
                  value={current[key] ?? "fill"}
                  onChange={(event) =>
                    change.mutate({
                      data: {
                        switches: {
                          ...current,
                          [key]: event.target.value as Choice,
                        },
                      },
                    })
                  }
                  className="min-h-11 rounded-xl border border-line-strong bg-surface px-3"
                >
                  {Object.entries(CHOICES).map(([value, text]) => (
                    <option key={value} value={value}>
                      {text}
                    </option>
                  ))}
                </select>
              </li>
            ))}
        </ul>
        {change.isError && (
          <p role="alert" className="text-danger">
            Could not save that. Try again.
          </p>
        )}
      </>
    );
  }
  return (
    <section aria-labelledby="fill-switches-heading" className="flex flex-col items-start gap-2">
      <h2 id="fill-switches-heading" className="text-h2 font-semibold">
        Form filling
      </h2>
      {body}
    </section>
  );
}
