import {
  type AutopilotSettingsIn,
  type AutopilotSettingsOut,
  AutopilotSettingsInTaxTermsItem,
  getGetAutopilotSettingsQueryKey,
  usePutAutopilotSettings,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { PrimaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";

const TAX_TERMS = Object.values(AutopilotSettingsInTaxTermsItem);
const TAX_LABELS = { w2: "W2", c2c: "C2C", "1099": "1099" } as const;
const MODES = [
  ["off", "Off: nothing new is prepared."],
  ["careful", "Careful: CareerOS prepares a list; you open each job and submit it yourself."],
] as const;

type Draft = Omit<AutopilotSettingsOut, "paused" | "pause_until" | "still_looking_due">;

// Only the fields this form edits: the API refuses fields it does not know, such as paused.
function toDraft(s: AutopilotSettingsOut): Draft {
  const {
    mode,
    daily_cap,
    company_cap,
    max_age_days,
    min_fit,
    tax_terms,
    review_direct,
    review_vendor_submitted,
    review_auto_prepared,
  } = s;
  return {
    mode,
    daily_cap,
    company_cap,
    max_age_days,
    min_fit,
    tax_terms,
    review_direct,
    review_vendor_submitted,
    review_auto_prepared,
  };
}

function NumberField(props: {
  label: string;
  hint: string;
  value: number;
  max: number;
  onChange: (value: number) => void;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="font-medium">{props.label}</span>
      <span className="text-small text-muted">{props.hint}</span>
      <input
        type="number"
        min={1}
        max={props.max}
        value={props.value}
        onChange={(event) => props.onChange(event.target.valueAsNumber)}
        className="min-h-11 w-24 rounded-full border border-line-strong bg-surface px-3"
      />
    </label>
  );
}

/** The person's autopilot rules. The pause is not part of this form: it has its own button. */
export function SettingsForm({ initial }: { initial: AutopilotSettingsOut }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(() => toDraft(initial));
  const save = usePutAutopilotSettings({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetAutopilotSettingsQueryKey(), saved),
    },
  });
  const change = (changed: Partial<Draft>) => setDraft((current) => ({ ...current, ...changed }));

  function submit() {
    // The pause comes from the server's latest answer, so saving never undoes a pause.
    const current = queryClient.getQueryData<AutopilotSettingsOut>(
      getGetAutopilotSettingsQueryKey(),
    );
    const data: AutopilotSettingsIn = { ...draft, pause_until: current?.pause_until ?? null };
    save.mutate({ data });
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      className="flex max-w-3xl flex-col gap-5"
    >
      <p className="rounded-card bg-info-bg px-4 py-3">
        Careful mode: nothing is sent without your click. CareerOS never submits, never types a
        password, never solves a CAPTCHA and never answers a legal question for you.
      </p>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 font-medium">Mode</legend>
        {MODES.map(([mode, words]) => (
          <label key={mode} className="inline-flex min-h-6 items-center gap-2">
            <input
              type="radio"
              name="autopilot-mode"
              checked={draft.mode === mode}
              onChange={() => change({ mode })}
            />
            {words}
          </label>
        ))}
      </fieldset>
      <div className="flex flex-wrap gap-6">
        <NumberField
          label="New jobs a day"
          hint="1 to 20. Prepare stops here."
          value={draft.daily_cap}
          max={20}
          onChange={(daily_cap) => change({ daily_cap })}
        />
        <NumberField
          label="Jobs at one company per day"
          hint="So one employer never gets a flood."
          value={draft.company_cap}
          max={20}
          onChange={(company_cap) => change({ company_cap })}
        />
        <NumberField
          label="Posted within (days)"
          hint="Older postings are left out."
          value={draft.max_age_days}
          max={60}
          onChange={(max_age_days) => change({ max_age_days })}
        />
      </div>
      <label className="flex flex-col gap-1">
        <span className="font-medium">Lowest fit</span>
        <select
          value={draft.min_fit}
          onChange={(event) =>
            change({ min_fit: event.target.value === "excellent" ? "excellent" : "good" })
          }
          className="min-h-11 w-56 rounded-full border border-line-strong bg-surface px-3"
        >
          <option value="good">Good or excellent</option>
          <option value="excellent">Excellent only</option>
        </select>
      </label>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 font-medium">Tax terms</legend>
        <p className="text-small text-muted">None ticked: any. Ticked: the job must say one.</p>
        <div className="flex flex-wrap gap-4">
          {TAX_TERMS.map((term) => (
            <Checkbox
              key={term}
              label={TAX_LABELS[term]}
              checked={draft.tax_terms.includes(term)}
              onChange={(on) =>
                change({
                  tax_terms: on
                    ? [...draft.tax_terms, term]
                    : draft.tax_terms.filter((t) => t !== term),
                })
              }
            />
          ))}
        </div>
      </fieldset>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 font-medium">Review before any run</legend>
        <p className="text-small text-muted">
          Ticked: a run in that lane starts only when you press Start a run.
        </p>
        <div className="flex flex-wrap gap-4">
          <Checkbox
            label="Jobs you found"
            checked={draft.review_direct}
            onChange={(on) => change({ review_direct: on })}
          />
          <Checkbox
            label="Jobs a vendor sent"
            checked={draft.review_vendor_submitted}
            onChange={(on) => change({ review_vendor_submitted: on })}
          />
          <Checkbox
            label="Jobs autopilot prepared"
            checked={draft.review_auto_prepared}
            onChange={(on) => change({ review_auto_prepared: on })}
          />
        </div>
      </fieldset>
      <div className="flex flex-wrap items-center gap-3">
        <PrimaryButton type="submit" busy={save.isPending}>
          {save.isPending ? "Saving…" : "Save settings"}
        </PrimaryButton>
        <output>
          {save.isSuccess && "Settings saved."}
          {save.isError && "Could not save. Check the numbers and try again."}
        </output>
      </div>
    </form>
  );
}
