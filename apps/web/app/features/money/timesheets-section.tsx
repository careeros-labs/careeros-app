import {
  ApiError,
  type TimesheetOut,
  useCreateTimesheet,
  useListTimesheets,
  useUpdateTimesheet,
} from "@careeros/api-client";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { dateText, useReloadMoney } from "./words";

const input = "min-h-9 rounded-xl border border-line-strong bg-surface px-3";
const STATUS: Record<TimesheetOut["status"], string> = {
  draft: "Draft",
  submitted: "Submitted",
  approved: "Approved",
  waiting_too_long: "Waiting too long",
};

// The app counts days in UTC, so "today" here is the UTC date too.
const todayUtc = () => new Date().toISOString().slice(0, 10);

function problem(error: unknown): string {
  if (error instanceof ApiError) {
    const fields = (error.details as { fields?: { msg?: string }[] } | undefined)?.fields;
    if (error.code === "validation_failed" && fields?.[0]?.msg) return fields[0].msg;
    if (error.code === "conflict") return "This contract already has a timesheet for that week.";
  }
  return "That did not work. Try again.";
}

function statusText(sheet: TimesheetOut): string {
  return sheet.status === "waiting_too_long"
    ? `Waiting too long: ${sheet.working_days_waiting} working days`
    : STATUS[sheet.status];
}

function WeekRow({ sheet }: { sheet: TimesheetOut }) {
  const reload = useReloadMoney();
  const update = useUpdateTimesheet({ mutation: { onSettled: reload } });
  const mark = (data: { submitted_on?: string; approved_on?: string }) =>
    update.mutate({ timesheetId: sheet.id, data });
  return (
    <tr>
      <th scope="row">Week of {dateText(sheet.week_start)}</th>
      <td>{Number(sheet.hours)} hours</td>
      <td>
        {statusText(sheet)}
        {update.isError && (
          <span role="alert" className="block text-small text-danger">
            {problem(update.error)}
          </span>
        )}
      </td>
      <td>
        {!sheet.submitted_on && (
          <SecondaryButton
            disabled={update.isPending}
            onClick={() => mark({ submitted_on: todayUtc() })}
          >
            Mark submitted
          </SecondaryButton>
        )}
        {sheet.submitted_on && !sheet.approved_on && (
          <SecondaryButton
            disabled={update.isPending}
            onClick={() => mark({ approved_on: todayUtc() })}
          >
            Mark approved
          </SecondaryButton>
        )}
      </td>
    </tr>
  );
}

/** Weekly timesheets for one contract: add a week, mark it submitted, then approved. */
export function TimesheetsSection({ contractId }: { contractId: string }) {
  const formId = useId();
  const reload = useReloadMoney();
  const [week, setWeek] = useState("");
  const [hours, setHours] = useState("");
  const sheets = useListTimesheets({ contract_id: contractId });
  const create = useCreateTimesheet({
    mutation: {
      onSuccess: () => {
        setWeek("");
        setHours("");
      },
      onSettled: reload,
    },
  });
  function add(event: FormEvent) {
    event.preventDefault();
    create.mutate({ data: { contract_id: contractId, week_start: week, hours: hours.trim() } });
  }
  const items = sheets.data?.items ?? [];
  return (
    <section
      aria-labelledby="timesheets-heading"
      className="flex flex-col gap-3 rounded-2xl border border-line p-4"
    >
      <h2 id="timesheets-heading" className="text-h2 font-semibold">
        Timesheets
      </h2>
      <p className="text-muted">
        A week waiting more than 3 working days for approval is marked, so you know to ask.
      </p>
      {sheets.isError && <p role="alert">Timesheets could not be loaded.</p>}
      {items.length > 0 && (
        <table className="w-full text-left">
          <caption className="sr-only">Weeks</caption>
          <thead>
            <tr>
              <th scope="col">Week</th>
              <th scope="col">Hours</th>
              <th scope="col">Status</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((sheet) => (
              <WeekRow key={sheet.id} sheet={sheet} />
            ))}
          </tbody>
        </table>
      )}
      <form aria-labelledby={formId} onSubmit={add} className="flex flex-wrap items-end gap-3">
        <h3 id={formId} className="w-full font-semibold">
          Add a week
        </h3>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Week starting (a Monday)</span>
          <input
            type="date"
            required
            value={week}
            onChange={(e) => setWeek(e.target.value)}
            className={input}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Hours</span>
          <input
            type="number"
            required
            min={0}
            max={168}
            step={0.25}
            value={hours}
            onChange={(e) => setHours(e.target.value)}
            className={input}
          />
        </label>
        <PrimaryButton type="submit" disabled={create.isPending}>
          Add week
        </PrimaryButton>
        {create.isError && (
          <p role="alert" className="w-full text-danger">
            {problem(create.error)}
          </p>
        )}
      </form>
    </section>
  );
}
