import {
  type WeeklyPlanIn,
  WeeklyPlanInDayMinutes,
  type WeeklyPlanOut,
} from "@careeros/api-client";
import { useState } from "react";

import { PrimaryButton } from "../../components/button";

const MINUTES = Object.values(WeeklyPlanInDayMinutes);
const field = "min-h-11 w-28 rounded-full border border-line-strong bg-surface px-3 font-normal";

function numberOrNull(text: string) {
  return text.trim() === "" ? null : Number(text);
}

/** Weekly targets and the daily time budget; empty means no target. */
export function PlanTargets({
  plan,
  onSave,
}: {
  plan: WeeklyPlanOut;
  onSave: (changes: Partial<WeeklyPlanIn>) => Promise<boolean>;
}) {
  const [apps, setApps] = useState(String(plan.week.applications_target ?? ""));
  const [messages, setMessages] = useState(String(plan.week.messages_target ?? ""));
  const [minutes, setMinutes] = useState(String(plan.day.minutes ?? ""));

  return (
    <form
      className="flex flex-wrap items-end gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        void onSave({
          applications_target: numberOrNull(apps),
          messages_target: numberOrNull(messages),
          day_minutes: numberOrNull(minutes) as WeeklyPlanIn["day_minutes"],
        });
      }}
    >
      <label className="flex flex-col gap-1 font-medium">
        Applications this week
        <input
          type="number"
          min={0}
          max={100}
          value={apps}
          onChange={(e) => setApps(e.target.value)}
          className={field}
        />
      </label>
      <label className="flex flex-col gap-1 font-medium">
        Messages this week
        <input
          type="number"
          min={0}
          max={50}
          value={messages}
          onChange={(e) => setMessages(e.target.value)}
          className={field}
        />
      </label>
      <label className="flex flex-col gap-1 font-medium">
        Time per day
        <select value={minutes} onChange={(e) => setMinutes(e.target.value)} className={field}>
          <option value="">No limit</option>
          {MINUTES.map((m) => (
            <option key={m} value={m}>
              {m} minutes
            </option>
          ))}
        </select>
      </label>
      <PrimaryButton type="submit">Save plan</PrimaryButton>
    </form>
  );
}
