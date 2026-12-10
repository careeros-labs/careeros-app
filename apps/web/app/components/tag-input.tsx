import { useId, useState } from "react";

type TagInputProps = {
  label: string;
  addLabel: string;
  values: string[];
  max: number;
  error?: string;
  onChange: (values: string[]) => void;
};

const MAX_LENGTH = 100;

/** Chips the user types: Enter, a comma or the Add button adds one; each chip has a Remove button. */
export function TagInput({ label, addLabel, values, max, error, onChange }: TagInputProps) {
  const [text, setText] = useState("");
  const errorId = useId();

  function add() {
    const value = text.trim().replace(/,$/, "").trim().slice(0, MAX_LENGTH);
    const known = values.some((v) => v.toLowerCase() === value.toLowerCase());
    if (value && !known && values.length < max) onChange([...values, value]);
    setText("");
  }

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 font-medium">{label}</legend>
      {values.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {values.map((value) => (
            <li key={value} className="inline-flex items-center rounded-full bg-primary-soft pl-3">
              <bdi>{value}</bdi>
              <button
                type="button"
                aria-label={`Remove ${value}`}
                onClick={() => onChange(values.filter((v) => v !== value))}
                // A 44 px hit area; the drawn × stays small in its middle.
                className="grid size-11 place-items-center rounded-full hover:bg-soft"
              >
                <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-2">
        <input
          type="text"
          aria-label={addLabel}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          value={text}
          maxLength={MAX_LENGTH}
          disabled={values.length >= max}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === ",") {
              event.preventDefault();
              add();
            }
          }}
          className="min-h-11 w-64 max-w-full rounded-full border border-line-strong bg-surface px-3"
        />
        <button
          type="button"
          onClick={add}
          className="min-h-11 rounded-full px-3 font-medium underline"
        >
          Add<span className="sr-only"> to {label}</span>
        </button>
      </div>
      {error && (
        <p id={errorId} className="text-small text-danger">
          {error}
        </p>
      )}
    </fieldset>
  );
}
