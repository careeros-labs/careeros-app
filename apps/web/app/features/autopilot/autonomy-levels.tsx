import {
  type AutonomyLevelsOut,
  getGetAutonomyLevelsQueryKey,
  useGetAutonomyLevels,
  useSetAutonomyLevel,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

const WORDS = [
  "Suggest: you do it.",
  "Prepare: CareerOS prepares it, you tap Yes.",
  "Undo window: it happens at a time shown, you can cancel.",
  "Act and tell: it happens and shows in your digest.",
  "Silent: it happens and shows only in the log.",
];

/** How much CareerOS may do alone, per task. A select offers only up to `allowed`:
 * higher levels are earned by clean runs and one tap (CO-AUTO-03), not picked. */
export function AutonomyLevels() {
  const queryClient = useQueryClient();
  const levels = useGetAutonomyLevels();
  const set = useSetAutonomyLevel({
    mutation: {
      onSuccess: (saved) =>
        queryClient.setQueryData<AutonomyLevelsOut>(
          getGetAutonomyLevelsQueryKey(),
          (old) => old && { tasks: old.tasks.map((t) => (t.task === saved.task ? saved : t)) },
        ),
    },
  });
  if (!levels.data) return null;
  return (
    <section aria-labelledby="autonomy-heading" className="flex max-w-3xl flex-col gap-3">
      <h2 id="autonomy-heading" className="text-h2 font-semibold">
        Autopilot levels
      </h2>
      <p className="text-small text-muted">
        A task goes higher only after a record of clean runs. Anything that sends in your name
        starts at Prepare.
      </p>
      <ul className="flex flex-col gap-3">
        {levels.data.tasks.map((t) => (
          <li key={t.task} className="flex flex-col gap-1">
            <label className="flex flex-wrap items-center gap-3">
              <span className="min-w-64 font-medium">{t.label}</span>
              <select
                value={t.level}
                disabled={set.isPending}
                onChange={(event) =>
                  set.mutate({ task: t.task, data: { level: Number(event.target.value) } })
                }
                className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
              >
                {WORDS.slice(0, Math.max(t.allowed, t.level) + 1).map((words, level) => (
                  <option key={level} value={level}>
                    {`L${level}`}
                  </option>
                ))}
              </select>
            </label>
            <span className="text-small text-muted">{WORDS[t.level]}</span>
            {t.dropped_reason && <span className="text-small">{t.dropped_reason}</span>}
          </li>
        ))}
      </ul>
      <output>{set.isError && "Could not save that level. Try again."}</output>
    </section>
  );
}
