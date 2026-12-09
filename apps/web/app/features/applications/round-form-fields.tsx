import {
  type RoundIn,
  RoundInFormat,
  RoundInOutcome,
  RoundInRoundType,
} from "@careeros/api-client";
import { type ChangeEvent, type FormEvent, type ReactNode, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { type RoundErrors, type RoundFields, outcomeLocked, readRoundForm } from "./round-form";
import { FORMAT_LABELS, OUTCOME_LABELS, ROUND_TYPE_LABELS, myZone } from "./round-words";

// shortcut: a short list of the zones US contract interviews come from; offer the full
// Intl.supportedValuesOf("timeZone") list if people ask for others.
const ZONES = [
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "Asia/Kolkata",
  "Europe/London",
  "UTC",
];
const box = "min-h-9 rounded-xl border border-line-strong bg-surface px-3";

type RoundFormProps = {
  name: string;
  initial: RoundFields;
  saving: boolean;
  failure: string | null;
  onSave: (data: RoundIn) => Promise<unknown>;
  onCancel: () => void;
};

/** The boxes of one round, checked here before anything is sent. */
export function RoundForm({ name, initial, saving, failure, onSave, onCancel }: RoundFormProps) {
  const [fields, setFields] = useState(initial);
  const [errors, setErrors] = useState<RoundErrors>({});
  const [now] = useState(() => new Date());
  const id = useId();
  const zone = myZone();
  const zones = [...new Set([zone, fields.other_tz, ...ZONES])];
  // Still open when a result is set but the start moved later, so it can be put back to Pending.
  const locked = outcomeLocked(fields.starts, now) && fields.outcome === "pending";
  // Set at once, unlike `saving`, which comes a moment later: a double click sends one request.
  const sending = useRef(false);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (sending.current) return;
    const result = readRoundForm(fields, now);
    if ("errors" in result) return setErrors(result.errors);
    setErrors({});
    sending.current = true;
    // A failure shows through `failure`; here it only frees the button again.
    void onSave(result.data)
      .catch(() => undefined)
      .finally(() => {
        sending.current = false;
      });
  }

  const control = (key: keyof RoundFields) => ({
    id: `${id}-${key}`,
    value: fields[key],
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setFields({ ...fields, [key]: event.target.value }),
    "aria-invalid": errors[key] ? true : undefined,
    "aria-describedby": errors[key] ? `${id}-${key}-error` : undefined,
  });
  const field = (key: keyof RoundFields, label: string, input: ReactNode) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-${key}`} className="text-small font-medium">
        {label}
      </label>
      {input}
      {errors[key] && (
        <p id={`${id}-${key}-error`} className="text-small text-danger">
          {errors[key]}
        </p>
      )}
    </div>
  );

  return (
    <form
      aria-label={name}
      noValidate
      onSubmit={submit}
      className="grid gap-3 rounded-2xl border border-line bg-surface p-4 sm:grid-cols-2"
    >
      {field(
        "round_type",
        "Round type",
        <select {...control("round_type")} className={box}>
          <option value="">Choose…</option>
          {Object.values(RoundInRoundType).map((type) => (
            <option key={type} value={type}>
              {ROUND_TYPE_LABELS[type]}
            </option>
          ))}
        </select>,
      )}
      {field(
        "format",
        "Format",
        <select {...control("format")} className={box}>
          <option value="">Not set</option>
          {Object.values(RoundInFormat).map((format) => (
            <option key={format} value={format}>
              {FORMAT_LABELS[format]}
            </option>
          ))}
        </select>,
      )}
      {field(
        "starts",
        "Starts (your time)",
        <input type="datetime-local" {...control("starts")} className={box} />,
      )}
      {field(
        "ends",
        "Ends (optional)",
        <input type="datetime-local" {...control("ends")} className={box} />,
      )}
      {field(
        "other_tz",
        "Interviewer's time zone",
        <select {...control("other_tz")} className={box}>
          {zones.map((z) => (
            <option key={z} value={z}>
              {z === zone ? `Same as mine (${z})` : z}
            </option>
          ))}
        </select>,
      )}
      {field(
        "with_whom",
        "With whom",
        <input maxLength={200} {...control("with_whom")} className={box} />,
      )}
      {field(
        "location",
        "Location",
        <input maxLength={200} {...control("location")} className={box} />,
      )}
      {field(
        "meeting_link",
        "Meeting link",
        <input type="url" maxLength={500} {...control("meeting_link")} className={box} />,
      )}
      {field(
        "outcome",
        "Result",
        <>
          <select
            {...control("outcome")}
            disabled={locked}
            aria-describedby={
              locked ? `${id}-outcome-hint` : control("outcome")["aria-describedby"]
            }
            className={box}
          >
            {Object.values(RoundInOutcome).map((outcome) => (
              <option key={outcome} value={outcome}>
                {OUTCOME_LABELS[outcome]}
              </option>
            ))}
          </select>
          {locked && (
            <p id={`${id}-outcome-hint`} className="text-small text-muted">
              You can set the result after the round starts.
            </p>
          )}
        </>,
      )}
      <div className="sm:col-span-2">
        {field(
          "notes",
          "Notes (only you see them)",
          <textarea maxLength={5000} rows={3} {...control("notes")} className={`${box} py-2`} />,
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
        <PrimaryButton type="submit" disabled={saving}>
          Save round
        </PrimaryButton>
        <SecondaryButton onClick={onCancel}>Cancel</SecondaryButton>
        {failure && (
          <p role="alert" className="text-small text-danger">
            {failure}
          </p>
        )}
      </div>
    </form>
  );
}
