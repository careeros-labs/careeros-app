import { useGetAutopilotEffort, useRecordActiveMinute } from "@careeros/api-client";
import { useEffect, useRef } from "react";

const MINUTE = 60_000;
const ACTIVE = ["pointerdown", "keydown", "scroll"] as const;

/** NFR-12: counts a minute only when the tab is visible and the person did something in it, so an
 * open, forgotten tab adds nothing. Only the minute is sent, never what was done. */
export function ActiveMinutePing() {
  const { mutate } = useRecordActiveMinute(); // stable across renders (TanStack Query v5)
  const acted = useRef(false);
  useEffect(() => {
    const mark = () => {
      acted.current = true;
    };
    for (const kind of ACTIVE) window.addEventListener(kind, mark, { passive: true });
    const timer = window.setInterval(() => {
      if (acted.current && document.visibilityState === "visible") mutate();
      acted.current = false;
    }, MINUTE);
    return () => {
      for (const kind of ACTIVE) window.removeEventListener(kind, mark);
      window.clearInterval(timer);
    };
  }, [mutate]);
  return null;
}

/** "About 4 min today · 31 min this week" (S08/S46 effort line). */
export function EffortLine() {
  const { data } = useGetAutopilotEffort();
  if (!data || data.week_minutes === 0) return null;
  return (
    <p className="text-small text-muted">
      About {data.today_minutes} min today · {data.week_minutes} min this week
      {data.suggest_fewer && (
        <span className="block">
          You spent more than 20 minutes on {data.long_days} of the last 7 days. Fewer job lanes and
          fewer cards a day can bring it back to about {data.goal_minutes} minutes.
        </span>
      )}
    </p>
  );
}
