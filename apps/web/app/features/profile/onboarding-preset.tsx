import {
  type AutopilotSettingsIn,
  type AutopilotSettingsOut,
  getGetAutopilotSettingsQueryKey,
  useGetAutopilotSettings,
  usePutAutopilotSettings,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";

const FIT = { good: "Good", excellent: "Excellent" } as const;

// The whole body: PUT replaces every setting, and the pause has its own button elsewhere.
function body(s: AutopilotSettingsOut, mode: AutopilotSettingsIn["mode"]): AutopilotSettingsIn {
  const { daily_cap, company_cap, max_age_days, min_fit, tax_terms, pause_until } = s;
  return { mode, daily_cap, company_cap, max_age_days, min_fit, tax_terms, pause_until };
}

/** CO-AUTO-11 step 6 of the book's setup: how much CareerOS does. Only Careful at launch (it
 * prepares; the person submits, level L1, decision D34); it shows what it sets before saving and
 * has an Undo. Balanced and Hands-off are named with when they open, never offered on day 1. */
export function OnboardingPreset() {
  const heading = useId();
  const queryClient = useQueryClient();
  const settings = useGetAutopilotSettings();
  const [before, setBefore] = useState<AutopilotSettingsOut | null>(null);
  const put = usePutAutopilotSettings({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetAutopilotSettingsQueryKey(), saved),
    },
  });
  if (!settings.data) return null;
  const s = settings.data;
  const on = s.mode === "careful";

  return (
    <section
      aria-labelledby={heading}
      className="flex flex-col gap-2 rounded-card border border-line p-4"
    >
      <h2 id={heading} className="text-h3 font-semibold">
        How much CareerOS does for you
      </h2>
      <p>
        Careful (the safe start): CareerOS prepares up to {s.daily_cap} jobs a day ({s.company_cap}{" "}
        per company, at most {s.max_age_days} days old, {FIT[s.min_fit]} fit or better) for you to
        open and submit yourself. Nothing is sent without you.
      </p>
      {on ? (
        <div className="flex flex-wrap items-center gap-3">
          <output className="font-medium">Careful is on.</output>
          {before && (
            <SecondaryButton
              busy={put.isPending}
              onClick={() =>
                put.mutate({ data: body(s, before.mode) }, { onSuccess: () => setBefore(null) })
              }
            >
              Undo
            </SecondaryButton>
          )}
        </div>
      ) : (
        <div>
          <PrimaryButton
            busy={put.isPending}
            onClick={() =>
              put.mutate({ data: body(s, "careful") }, { onSuccess: () => setBefore(s) })
            }
          >
            Turn on Careful
          </PrimaryButton>
        </div>
      )}
      {put.isError && (
        <p role="alert" className="text-danger">
          Could not save. Try again.
        </p>
      )}
      <p className="text-small text-muted">Balanced: opens after your first 7 days.</p>
      <p className="text-small text-muted">
        Hands-off: opens task by task, once you have approved enough of that kind.
      </p>
    </section>
  );
}
