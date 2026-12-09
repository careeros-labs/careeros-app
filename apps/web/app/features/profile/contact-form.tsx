import { type ContactDetails, getGetContactQueryKey, usePutContact } from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { PrimaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import {
  CONTACT_FIELDS,
  CONTACT_KEYS,
  CONTACT_NOTES,
  type ContactField,
  checkContact,
  toContactDraft,
  toContactInput,
} from "./contact";
import { FIX_MESSAGE, fieldErrors } from "./preferences";

type TextFieldProps = {
  field: ContactField;
  value: string;
  error?: string;
  onChange: (value: string) => void;
};

function TextField({ field, value, error, onChange }: TextFieldProps) {
  const errorId = useId();
  const { label, autoComplete, type } = CONTACT_FIELDS[field];
  return (
    <div className="flex flex-col gap-1">
      <label className="flex flex-col gap-1 font-medium">
        {label}
        <input
          type={type}
          name={field}
          autoComplete={autoComplete}
          inputMode={field === "years_experience" ? "numeric" : undefined}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className="min-h-9 rounded-full border border-line-strong bg-surface px-3 font-normal"
        />
      </label>
      {error && (
        <p id={errorId} className="text-small text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

type ContactFormProps = { profileId: string; initial: ContactDetails };

export function ContactForm({ profileId, initial }: ContactFormProps) {
  const queryClient = useQueryClient();
  const put = usePutContact();
  const [draft, setDraft] = useState(() => toContactDraft(initial));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [status, setStatus] = useState("");

  async function submit() {
    setStatus("");
    const found = checkContact(draft);
    if (Object.keys(found).length > 0) {
      setErrors(found);
      setStatus(FIX_MESSAGE);
      return;
    }
    try {
      const saved = await put.mutateAsync({ profileId, data: toContactInput(draft) });
      queryClient.setQueryData(getGetContactQueryKey(profileId), saved);
      setErrors({});
      setStatus("Saved. The extension will use these on job forms.");
    } catch (error) {
      const sent = fieldErrors(error, {}, CONTACT_NOTES);
      setErrors(sent);
      setStatus(Object.keys(sent).length > 0 ? FIX_MESSAGE : "Could not save. Try again.");
    }
  }

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      className="flex max-w-3xl flex-col gap-4"
    >
      <div className="grid items-start gap-4 sm:grid-cols-2">
        {CONTACT_KEYS.map((field) => {
          const text = (
            <TextField
              key={field}
              field={field}
              value={draft[field]}
              error={errors[field]}
              onChange={(value) => setDraft((current) => ({ ...current, [field]: value }))}
            />
          );
          if (field !== "phone") return text;
          return (
            <div key={field} className="flex flex-col gap-2">
              {text}
              <Checkbox
                label="Store my phone number so the extension can fill it."
                checked={draft.phone_consent}
                error={errors.phone_consent}
                onChange={(phone_consent) => setDraft((current) => ({ ...current, phone_consent }))}
              />
            </div>
          );
        })}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <PrimaryButton type="submit" disabled={put.isPending}>
          {put.isPending ? "Saving…" : "Save contact details"}
        </PrimaryButton>
        <output>{status}</output>
      </div>
    </form>
  );
}
