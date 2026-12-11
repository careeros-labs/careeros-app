import type { FitOut } from "@careeros/api-client";

import { FIT_LABELS } from "./format";

// The fit's colour follows its band and always comes with the word (lab jobs.html: Strong blue, Good lavender, else slate).
const FIT_HUE: Record<FitOut["label"], string> = {
  excellent: "blue",
  good: "blue",
  fair: "lav",
  low: "slate",
};

/** "86 · Excellent" in its band colour; screen readers hear "Match 86 · Excellent". */
export function FitMark({ fit }: { fit: Pick<FitOut, "score" | "label"> }) {
  const hue = FIT_HUE[fit.label];
  return (
    <span
      className="shrink-0 rounded-full px-2 py-0.5 text-small font-semibold"
      style={{ background: `var(--h-${hue}-bg)`, color: `var(--h-${hue})` }}
    >
      <span className="sr-only">
        Match {fit.score} · {FIT_LABELS[fit.label]}
      </span>
      <span aria-hidden="true">
        {fit.score} · {FIT_LABELS[fit.label]}
      </span>
    </span>
  );
}
