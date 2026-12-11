import { type DayOut, type WeeklyPlanIn, useGetToday } from "@careeros/api-client";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";

const MAX_TASKS = 5; // the API's limit for one day (WeeklyPlanIn.tasks)
const MAX_IDEAS = 3;

/** Today's tasks: your own, or next steps from Today's follow-ups and saved jobs. */
export function DayPlan({
  day,
  onSave,
  showIdeas = true,
}: {
  day: DayOut;
  /** Off on Today: the ideas are the follow-ups and saved jobs that "Waiting on you" already lists. */
  showIdeas?: boolean;
  onSave: (changes: Partial<WeeklyPlanIn>) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState("");
  const today = useGetToday();
  const full = day.tasks.length >= MAX_TASKS;
  const taken = new Set(day.tasks.map((t) => t.text));
  const ideas = !showIdeas
    ? []
    : [...(today.data?.follow_ups_due ?? []), ...(today.data?.saved_not_applied ?? [])]
        .map((item) => item.next_step)
        .filter((text) => !taken.has(text))
        .slice(0, MAX_IDEAS);

  const add = (text: string) => onSave({ tasks: [...day.tasks, { text, done: false }] });

  return (
    <div className="flex flex-col gap-3">
      {day.tasks.length > 0 && (
        <ul aria-label="Today's tasks" className="flex flex-col gap-2">
          {day.tasks.map((task, i) => (
            <li key={`${i}-${task.text}`}>
              <Checkbox
                label={task.text}
                checked={task.done ?? false}
                onChange={(done) =>
                  void onSave({
                    tasks: day.tasks.map((t, j) => (j === i ? { ...t, done } : t)),
                  })
                }
              />
            </li>
          ))}
        </ul>
      )}
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          const text = draft.trim();
          if (text) void add(text).then((saved) => saved && setDraft(""));
        }}
      >
        <label className="flex grow flex-col gap-1 font-medium">
          New task
          <input
            value={draft}
            maxLength={200}
            disabled={full}
            onChange={(e) => setDraft(e.target.value)}
            className="min-h-11 rounded-full border border-line-strong bg-surface px-3 font-normal"
          />
        </label>
        <SecondaryButton type="submit" disabled={full}>
          Add task
        </SecondaryButton>
      </form>
      {full && <p className="text-small text-muted">5 tasks is the most for one day.</p>}
      {!full && ideas.length > 0 && (
        <ul aria-label="Ideas from Today" className="flex flex-col gap-2">
          {ideas.map((text) => (
            <li key={text} className="flex items-center justify-between gap-3">
              <span className="text-muted">{text}</span>
              <SecondaryButton aria-label={`Add: ${text}`} onClick={() => void add(text)}>
                Add
              </SecondaryButton>
            </li>
          ))}
        </ul>
      )}
      <p>{day.summary}</p>
    </div>
  );
}
