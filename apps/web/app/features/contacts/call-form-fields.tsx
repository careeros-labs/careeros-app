import { type CallIn, type PersonOut, PromiseInWhoOwes } from "@careeros/api-client";
import { type FormEvent, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import {
  BLANK_PROMISE,
  type CallErrors,
  type CallFields,
  type PromiseFields,
  WHO_OWES_LABELS,
  blankCall,
  readCallForm,
} from "./call-form";

const box = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";
const MAX_PROMISES = 10;

type CallFormProps = {
  person: PersonOut;
  saving: boolean;
  failure: string | null;
  onSave: (data: CallIn) => Promise<unknown>;
  onCancel: () => void;
};

function PromiseRow({
  row,
  onChange,
  onRemove,
}: {
  row: PromiseFields;
  onChange: (row: PromiseFields) => void;
  onRemove: () => void;
}) {
  const id = useId();
  return (
    <li className="flex flex-wrap items-end gap-2">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-who`} className="text-small font-medium">
          Who owes it
        </label>
        <select
          id={`${id}-who`}
          value={row.who_owes}
          onChange={(e) => onChange({ ...row, who_owes: e.target.value })}
          className={box}
        >
          {Object.values(PromiseInWhoOwes).map((who) => (
            <option key={who} value={who}>
              {WHO_OWES_LABELS[who]}
            </option>
          ))}
        </select>
      </div>
      <div className="flex min-w-48 flex-1 flex-col gap-1">
        <label htmlFor={`${id}-text`} className="text-small font-medium">
          What was promised
        </label>
        <input
          id={`${id}-text`}
          maxLength={300}
          value={row.text}
          onChange={(e) => onChange({ ...row, text: e.target.value })}
          className={box}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-due`} className="text-small font-medium">
          By when
        </label>
        <input
          id={`${id}-due`}
          type="date"
          value={row.due_on}
          onChange={(e) => onChange({ ...row, due_on: e.target.value })}
          className={box}
        />
      </div>
      <SecondaryButton aria-label="Remove this promise" onClick={onRemove}>
        Remove
      </SecondaryButton>
    </li>
  );
}

/** The boxes of one call, checked here before anything is sent. Same shape as PersonForm. */
export function CallForm({ person, saving, failure, onSave, onCancel }: CallFormProps) {
  const [fields, setFields] = useState<CallFields>(() => blankCall(new Date()));
  const [errors, setErrors] = useState<CallErrors>({});
  const id = useId();
  // Set at once, unlike `saving`, which comes a moment later: a double click sends one request.
  const sending = useRef(false);
  const set = (changed: Partial<CallFields>) => setFields({ ...fields, ...changed });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (sending.current) return;
    const result = readCallForm(fields);
    if ("errors" in result) return setErrors(result.errors);
    setErrors({});
    sending.current = true;
    void onSave(result.data)
      .catch(() => undefined)
      .finally(() => {
        sending.current = false;
      });
  }

  const text = (key: "told_rate" | "told_availability", label: string, max: number) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-${key}`} className="text-small font-medium">
        {label}
      </label>
      <input
        id={`${id}-${key}`}
        maxLength={max}
        value={fields[key]}
        onChange={(e) => set({ [key]: e.target.value })}
        className={box}
      />
    </div>
  );

  return (
    <form
      aria-label="New call"
      noValidate
      onSubmit={submit}
      className="grid gap-3 rounded-2xl border border-line bg-surface p-4 sm:grid-cols-2"
    >
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-when`} className="text-small font-medium">
          When
        </label>
        <input
          id={`${id}-when`}
          type="datetime-local"
          value={fields.when}
          aria-invalid={errors.when ? true : undefined}
          aria-describedby={errors.when ? `${id}-when-error` : undefined}
          onChange={(e) => set({ when: e.target.value })}
          className={box}
        />
        {errors.when && (
          <p id={`${id}-when-error`} className="text-small text-danger">
            {errors.when}
          </p>
        )}
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-rtr`} className="text-small font-medium">
          RTR given
        </label>
        <select
          id={`${id}-rtr`}
          value={fields.rtr_given}
          onChange={(e) =>
            set({
              rtr_given: e.target.value === "yes" ? "yes" : e.target.value === "no" ? "no" : "",
            })
          }
          className={box}
        >
          <option value="">Not discussed</option>
          <option value="yes">Yes</option>
          <option value="no">No</option>
        </select>
      </div>
      {text("told_rate", "Rate I quoted", 60)}
      {text("told_availability", "Availability I gave", 120)}
      {person.applications.length > 0 && (
        <fieldset className="flex flex-col gap-1 sm:col-span-2">
          <legend className="text-small font-medium">About</legend>
          {person.applications.map(({ application_id, job }) => (
            <label key={application_id} className="inline-flex items-center gap-2">
              <input
                type="checkbox"
                checked={fields.application_ids.includes(application_id)}
                onChange={(e) =>
                  set({
                    application_ids: e.target.checked
                      ? [...fields.application_ids, application_id]
                      : fields.application_ids.filter((a) => a !== application_id),
                  })
                }
                className="size-4"
              />
              {job.title}
            </label>
          ))}
        </fieldset>
      )}
      <div className="flex flex-col gap-1 sm:col-span-2">
        <label htmlFor={`${id}-notes`} className="text-small font-medium">
          Notes (only you see them)
        </label>
        <textarea
          id={`${id}-notes`}
          rows={3}
          maxLength={5000}
          value={fields.notes}
          onChange={(e) => set({ notes: e.target.value })}
          className={`${box} py-2`}
        />
      </div>
      <fieldset className="flex flex-col gap-2 sm:col-span-2">
        <legend className="text-small font-medium">Promises</legend>
        <ul className="flex flex-col gap-2">
          {fields.promises.map((row, at) => (
            <PromiseRow
              // Rows have no id until saved; their place is stable while the form is open.
              key={at}
              row={row}
              onChange={(next) =>
                set({ promises: fields.promises.map((p, i) => (i === at ? next : p)) })
              }
              onRemove={() => set({ promises: fields.promises.filter((_, i) => i !== at) })}
            />
          ))}
        </ul>
        {errors.promises && <p className="text-small text-danger">{errors.promises}</p>}
        <div>
          <SecondaryButton
            disabled={fields.promises.length >= MAX_PROMISES}
            onClick={() => set({ promises: [...fields.promises, BLANK_PROMISE] })}
          >
            Add a promise
          </SecondaryButton>
        </div>
      </fieldset>
      <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
        <PrimaryButton type="submit" disabled={saving}>
          Save call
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
