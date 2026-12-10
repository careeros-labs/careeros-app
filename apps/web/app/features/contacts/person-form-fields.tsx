import { type PersonIn, PersonInRole } from "@careeros/api-client";
import { type ChangeEvent, type FormEvent, type ReactNode, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { TagInput } from "../../components/tag-input";
import { type PersonErrors, type PersonFields, ROLE_LABELS, readPersonForm } from "./person-form";

const box = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";
type TextKey = Exclude<keyof PersonFields, "tags">;

type PersonFormProps = {
  name: string;
  initial: PersonFields;
  saving: boolean;
  failure: string | null;
  onSave: (data: PersonIn) => Promise<unknown>;
  onCancel: () => void;
};

/** The boxes of one contact, checked here before anything is sent. Same shape as RoundForm. */
export function PersonForm({ name, initial, saving, failure, onSave, onCancel }: PersonFormProps) {
  const [fields, setFields] = useState(initial);
  const [errors, setErrors] = useState<PersonErrors>({});
  const id = useId();
  // Set at once, unlike `saving`, which comes a moment later: a double click sends one request.
  const sending = useRef(false);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (sending.current) return;
    const result = readPersonForm(fields);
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

  const control = (key: TextKey) => ({
    id: `${id}-${key}`,
    value: fields[key],
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setFields({ ...fields, [key]: event.target.value }),
    "aria-invalid": errors[key] ? true : undefined,
    "aria-describedby": errors[key] ? `${id}-${key}-error` : undefined,
  });
  const field = (key: TextKey, label: string, input: ReactNode) => (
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
  const text = (key: TextKey, label: string, max: number, type = "text") =>
    field(key, label, <input type={type} maxLength={max} {...control(key)} className={box} />);

  return (
    <form
      aria-label={name}
      noValidate
      onSubmit={submit}
      className="grid gap-3 rounded-2xl border border-line bg-surface p-4 sm:grid-cols-2"
    >
      {text("name", "Name", 120)}
      {field(
        "role",
        "Who they are",
        <select {...control("role")} className={box}>
          <option value="">Choose…</option>
          {Object.values(PersonInRole).map((role) => (
            <option key={role} value={role}>
              {ROLE_LABELS[role]}
            </option>
          ))}
        </select>,
      )}
      {text("company", "Company or vendor", 160)}
      {text("title", "Their job title", 120)}
      {text("email", "Email", 254, "email")}
      {text("phone", "Phone", 30, "tel")}
      {text("linkedin_url", "LinkedIn URL", 300, "url")}
      {text("last_contacted_on", "Last contacted", 10, "date")}
      <div className="sm:col-span-2">
        <TagInput
          label="Tags"
          addLabel="New tag"
          values={fields.tags}
          max={10}
          error={errors.tags}
          onChange={(tags) => setFields({ ...fields, tags })}
        />
      </div>
      <div className="sm:col-span-2">
        {field(
          "notes",
          "Notes (only you see them)",
          <textarea maxLength={2000} rows={3} {...control("notes")} className={`${box} py-2`} />,
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
        <PrimaryButton type="submit" disabled={saving}>
          Save contact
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
