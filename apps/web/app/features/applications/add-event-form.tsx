import { type EventIn, type EventInType, useAddApplicationEvent } from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton } from "../../components/button";
import { reloadTracker } from "./stage-select";
import { EVENT_CHOICES } from "./timeline-words";

const box = "min-h-9 rounded-xl border border-line-strong bg-surface px-3";
const DAY = 86_400_000;
// "2026-12-20" on this computer's calendar, as a date box wants it.
const isoDay = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

/** "Add a note", "I sent a follow-up", "They replied" or "Snooze until…" on one application. */
export function AddEventForm({ applicationId }: { applicationId: string }) {
  const queryClient = useQueryClient();
  const id = useId();
  const [type, setType] = useState<EventInType>("note");
  const [note, setNote] = useState("");
  const [remindOn, setRemindOn] = useState("");
  const [problem, setProblem] = useState<"note" | "day" | null>(null);
  const [today] = useState(() => new Date());
  // One key per click: a double click or a retried request adds one row, not two.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const add = useAddApplicationEvent({
    request: { headers: { "Idempotency-Key": key } },
    mutation: {
      onSuccess: () => {
        setNote("");
        setRemindOn("");
      },
      onSettled: () => {
        setKey(crypto.randomUUID());
        return reloadTracker(queryClient, applicationId);
      },
    },
  });
  const snooze = type === "follow_up_snoozed";

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = note.trim();
    if (type === "note" && !text) return setProblem("note");
    if (snooze && !remindOn) return setProblem("day");
    setProblem(null);
    const data: EventIn = { type };
    if (text) data.note = text;
    if (snooze) data.remind_on = remindOn;
    add.mutate({ applicationId, data });
  }

  return (
    <form
      aria-label="Add to the timeline"
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-2"
    >
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          What happened
          <select
            value={type}
            onChange={(event) => {
              const picked = EVENT_CHOICES.find(([value]) => value === event.target.value);
              if (picked) setType(picked[0]);
            }}
            className={box}
          >
            {EVENT_CHOICES.map(([value, words]) => (
              <option key={value} value={value}>
                {words}
              </option>
            ))}
          </select>
        </label>
        {snooze && (
          <label className="flex flex-col gap-1">
            Remind me on
            <input
              type="date"
              value={remindOn}
              min={isoDay(new Date(today.getTime() + DAY))}
              max={isoDay(new Date(today.getTime() + 60 * DAY))}
              aria-invalid={problem === "day" ? true : undefined}
              aria-describedby={problem === "day" ? `${id}-problem` : undefined}
              onChange={(event) => setRemindOn(event.target.value)}
              className={box}
            />
          </label>
        )}
      </div>
      <label className="flex flex-col gap-1">
        Note
        <textarea
          value={note}
          maxLength={2000}
          rows={2}
          aria-invalid={problem === "note" ? true : undefined}
          aria-describedby={problem === "note" ? `${id}-problem` : undefined}
          onChange={(event) => setNote(event.target.value)}
          className="rounded-xl border border-line-strong bg-surface px-3 py-2"
        />
      </label>
      {problem && (
        <p id={`${id}-problem`} className="text-small text-danger">
          {problem === "note" ? "Write the note first." : "Pick the day to be reminded."}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <PrimaryButton type="submit" disabled={add.isPending}>
          Add
        </PrimaryButton>
        {add.isError && (
          <p role="alert" className="text-small text-danger">
            Could not add it. Try again.
          </p>
        )}
      </div>
    </form>
  );
}
