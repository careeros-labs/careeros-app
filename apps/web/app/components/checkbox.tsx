import { useId } from "react";

type CheckboxProps = {
  label: string;
  checked: boolean;
  error?: string;
  onChange: (checked: boolean) => void;
};

/** A labelled checkbox with its error right under it, linked so screen readers read both. */
export function Checkbox({ label, checked, error, onChange }: CheckboxProps) {
  const errorId = useId();
  return (
    <div className="flex flex-col gap-1">
      <label className="inline-flex min-h-11 items-start gap-2 py-2.5">
        <input
          type="checkbox"
          checked={checked}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          onChange={(event) => onChange(event.target.checked)}
          className="mt-1 size-4 shrink-0"
        />
        {label}
      </label>
      {error && (
        <p id={errorId} className="text-small text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
