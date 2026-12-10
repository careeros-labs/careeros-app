import {
  type Availability,
  getGetAvailabilityQueryKey,
  useGetAvailability,
  usePutAvailability,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const ZONES = Intl.supportedValuesOf("timeZone");
const THIS_DEVICE = Intl.DateTimeFormat().resolvedOptions().timeZone;

// A weekly row has a weekday, a one-off row has a date.
type Row = { weekday?: number; on?: string; starts: string; ends: string };

const hhmm = (time: string) => time.slice(0, 5);

function rowsOf(saved: Availability): Row[] {
  const weekly = (saved.weekly ?? []).map((w) => ({ ...w, on: undefined }));
  const dates = (saved.dates ?? []).map((d) => ({ ...d, weekday: undefined }));
  return [...weekly, ...dates].map((r) => ({ ...r, starts: hhmm(r.starts), ends: hhmm(r.ends) }));
}

function problemOf(rows: Row[]): string {
  if (rows.some((r) => r.weekday === undefined && !r.on))
    return "Pick a date for each one-off time.";
  if (rows.some((r) => !r.starts || !r.ends || r.ends <= r.starts)) {
    return "Each time must end after it starts.";
  }
  return "";
}

function WindowsForm({ initial }: { initial: Availability }) {
  const queryClient = useQueryClient();
  const nothingSaved = !initial.weekly?.length && !initial.dates?.length;
  const [zone, setZone] = useState(nothingSaved ? THIS_DEVICE : (initial.time_zone ?? "UTC"));
  const [rows, setRows] = useState(() => rowsOf(initial));
  const [problem, setProblem] = useState("");
  const problemId = useId();
  const save = usePutAvailability({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetAvailabilityQueryKey(), saved),
    },
  });

  const change = (index: number, patch: Partial<Row>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)));

  function submit() {
    save.reset();
    const found = problemOf(rows);
    setProblem(found);
    if (found) return;
    const times = (r: Row) => ({ starts: r.starts, ends: r.ends });
    save.mutate({
      data: {
        time_zone: zone,
        weekly: rows.flatMap((r) =>
          r.weekday === undefined ? [] : [{ weekday: r.weekday, ...times(r) }],
        ),
        dates: rows.flatMap((r) =>
          r.weekday === undefined ? [{ on: r.on ?? "", ...times(r) }] : [],
        ),
      },
    });
  }

  const input = "min-h-11 rounded-full border border-line-strong bg-surface px-3";
  const invalid = {
    "aria-invalid": problem ? true : undefined,
    "aria-describedby": problem ? problemId : undefined,
  };

  return (
    <>
      <label className="inline-flex items-center gap-2">
        Time zone
        <select value={zone} onChange={(event) => setZone(event.target.value)} className={input}>
          {ZONES.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
      </label>
      {rows.length === 0 && (
        <p>No times saved. Scheduling replies stay drafts for you to finish.</p>
      )}
      <ul className="flex flex-col gap-2">
        {rows.map((row, index) => (
          <li key={index} className="flex flex-wrap items-center gap-2">
            {row.weekday === undefined ? (
              <label className="inline-flex items-center gap-2">
                On
                <input
                  type="date"
                  value={row.on ?? ""}
                  onChange={(event) => change(index, { on: event.target.value })}
                  className={input}
                  {...invalid}
                />
              </label>
            ) : (
              <label className="inline-flex items-center gap-2">
                Every
                <select
                  value={row.weekday}
                  onChange={(event) => change(index, { weekday: Number(event.target.value) })}
                  className={input}
                >
                  {DAYS.map((day, n) => (
                    <option key={day} value={n}>
                      {day}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="inline-flex items-center gap-2">
              From
              <input
                type="time"
                value={row.starts}
                onChange={(event) => change(index, { starts: event.target.value })}
                className={input}
                {...invalid}
              />
            </label>
            <label className="inline-flex items-center gap-2">
              To
              <input
                type="time"
                value={row.ends}
                onChange={(event) => change(index, { ends: event.target.value })}
                className={input}
                {...invalid}
              />
            </label>
            <button
              type="button"
              onClick={() => setRows(rows.filter((_, i) => i !== index))}
              className="min-h-11 px-2 underline"
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        <SecondaryButton
          onClick={() => setRows([...rows, { weekday: 0, starts: "09:00", ends: "12:00" }])}
        >
          Add a weekly time
        </SecondaryButton>
        <SecondaryButton
          onClick={() => setRows([...rows, { on: "", starts: "09:00", ends: "12:00" }])}
        >
          Add a one-off date
        </SecondaryButton>
        <SecondaryButton busy={save.isPending} onClick={submit}>
          Save
        </SecondaryButton>
      </div>
      {problem && (
        <p id={problemId} className="text-small text-danger">
          {problem}
        </p>
      )}
      <output>
        {save.isSuccess && "Saved."}
        {save.isError && "Could not save. Try again."}
      </output>
    </>
  );
}

/** The times the person can take calls; interview-scheduling replies offer only these. */
export function AvailabilitySection() {
  const saved = useGetAvailability();
  return (
    <section aria-labelledby="availability-heading" className="flex flex-col items-start gap-2">
      <h2 id="availability-heading" className="text-h2 font-semibold">
        When can you take calls?
      </h2>
      <p className="text-muted">
        When a recruiter asks for a time, CareerOS offers only these times, in your time zone. A
        time ends on the day it starts; for a late call, end it at 23:59.
      </p>
      {saved.isPending ? (
        <p className="text-muted">Loading…</p>
      ) : saved.isError ? (
        <p role="alert">
          Your call times could not be loaded.{" "}
          <button type="button" onClick={() => void saved.refetch()} className="underline">
            Try again
          </button>
        </p>
      ) : (
        <WindowsForm initial={saved.data} />
      )}
    </section>
  );
}
