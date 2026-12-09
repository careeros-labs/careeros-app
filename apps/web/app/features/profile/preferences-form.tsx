import {
  type PreferencesOutput,
  RateFloorInputPeriod,
  getGetPreferencesQueryKey,
  getListProfilesQueryKey,
  getSearchJobsQueryKey,
  useCreateProfile,
  usePutPreferences,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId, useState } from "react";

import { PrimaryButton } from "../../components/button";
import { Chip } from "../../components/chip";
import { TagInput } from "../../components/tag-input";
import { EMPLOYMENT_LABELS, TAX_TERM_LABELS } from "../../lib/job-labels";
import {
  type Draft,
  FLOOR_TERMS,
  TERMS,
  checkDraft,
  fieldErrors,
  toDraft,
  toInput,
} from "./preferences";

type Workplace = NonNullable<Draft["workplace"]>;
const WORKPLACES: [Workplace | null, string][] = [
  ["onsite_or_remote", "Onsite or remote"],
  ["onsite_preferred", "Onsite preferred"],
  ["remote_preferred", "Remote preferred"],
  ["remote_only", "Remote only"],
  [null, "No preference"],
];

const PERIOD_WORDS: Record<RateFloorInputPeriod, string> = {
  hour: "hour",
  day: "day",
  week: "week",
  month: "month",
  year: "year",
  unknown: "not sure",
};

// The pills shown; the API knows more values, which stay as they were saved.
const EMPLOYMENT_PILLS = ["contract", "contract_to_hire", "full_time", "part_time"] as const;
const TAX_PILLS = ["c2c", "w2", "1099"] as const;

function toggle<T>(list: T[] | undefined, value: T): T[] {
  return list?.includes(value) ? list.filter((v) => v !== value) : [...(list ?? []), value];
}

function Pills({ label, error, children }: { label: string; error?: string; children: ReactNode }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 font-medium">{label}</legend>
      <div className="flex flex-wrap gap-1.5">{children}</div>
      {error && <p className="text-small text-danger">{error}</p>}
    </fieldset>
  );
}

function RateRow({
  term,
  draft,
  error,
  onChange,
}: {
  term: keyof Draft["rates"];
  draft: Draft;
  error?: string;
  onChange: (row: Draft["rates"][typeof term]) => void;
}) {
  const errorId = useId();
  const row = draft.rates[term];
  const label = FLOOR_TERMS[term].label;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-20 font-medium">{label}</span>
        <span aria-hidden="true">$</span>
        <input
          type="text"
          inputMode="decimal"
          aria-label={`${label} lowest pay`}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          placeholder="No floor"
          value={row.amount}
          onChange={(event) => onChange({ ...row, amount: event.target.value })}
          className="min-h-9 w-32 rounded-full border border-line-strong bg-surface px-3"
        />
        <select
          aria-label={`${label} pay per`}
          value={row.period}
          onChange={(event) => {
            const period = Object.values(RateFloorInputPeriod).find(
              (p) => p === event.target.value,
            );
            if (period) onChange({ ...row, period });
          }}
          className="min-h-9 rounded-full border border-line-strong bg-surface px-3"
        >
          {Object.values(RateFloorInputPeriod).map((period) => (
            <option key={period} value={period}>
              per {PERIOD_WORDS[period]}
            </option>
          ))}
        </select>
      </div>
      {error && (
        <p id={errorId} className="text-small text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

type PreferencesFormProps = { profileId: string | undefined; initial: PreferencesOutput };

export function PreferencesForm({ profileId, initial }: PreferencesFormProps) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(() => toDraft(initial));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [status, setStatus] = useState("");
  const createProfile = useCreateProfile();
  const put = usePutPreferences();
  const saving = createProfile.isPending || put.isPending;

  const set = (patch: Partial<Draft>) => setDraft((current) => ({ ...current, ...patch }));

  async function save() {
    setStatus("");
    const found = checkDraft(draft);
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    const data = toInput(draft);
    try {
      // The first Save also makes the user's first profile.
      const id =
        profileId ?? (await createProfile.mutateAsync({ data: { name: "My profile" } })).id;
      const saved = await put.mutateAsync({ profileId: id, data });
      // Cached first, so a new profile's form is not swapped for a loading state.
      queryClient.setQueryData(getGetPreferencesQueryKey(id), saved);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: getListProfilesQueryKey() }),
        // Fit depends on these preferences.
        queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey() }),
      ]);
      setStatus("Saved. Jobs now show how well they fit you.");
    } catch (error) {
      const byField = fieldErrors(error, data);
      setErrors(byField);
      setStatus(
        Object.keys(byField).length > 0
          ? "Some answers need a fix. See the notes below each one."
          : "Could not save. Try again.",
      );
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
      className="flex max-w-3xl flex-col gap-6"
    >
      <TagInput
        label="Job titles"
        addLabel="Add a job title"
        values={draft.titles ?? []}
        max={20}
        error={errors.titles}
        onChange={(titles) => set({ titles })}
      />
      <TagInput
        label="Places"
        addLabel="Add a city or state"
        values={draft.places ?? []}
        max={20}
        error={errors.places}
        onChange={(places) => set({ places })}
      />
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 font-medium">Where you want to work</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          {WORKPLACES.map(([value, label]) => (
            <label key={label} className="inline-flex min-h-6 items-center gap-2">
              <input
                type="radio"
                name="workplace"
                checked={(draft.workplace ?? null) === value}
                onChange={() => set({ workplace: value })}
              />
              {label}
            </label>
          ))}
        </div>
        {errors.workplace && <p className="text-small text-danger">{errors.workplace}</p>}
      </fieldset>
      <Pills label="Job types" error={errors.employment_types}>
        {EMPLOYMENT_PILLS.map((type) => (
          <Chip
            key={type}
            selected={draft.employment_types?.includes(type) ?? false}
            onClick={() => set({ employment_types: toggle(draft.employment_types, type) })}
          >
            {EMPLOYMENT_LABELS[type]}
          </Chip>
        ))}
      </Pills>
      <Pills label="Tax terms" error={errors.tax_terms}>
        {TAX_PILLS.map((term) => (
          <Chip
            key={term}
            selected={draft.tax_terms?.includes(term) ?? false}
            onClick={() => set({ tax_terms: toggle(draft.tax_terms, term) })}
          >
            {TAX_TERM_LABELS[term]}
          </Chip>
        ))}
      </Pills>
      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 font-medium">Lowest pay you will take, per tax term</legend>
        <p className="text-small text-muted">
          Leave a row empty when you have no floor. Missing pay on a job is never read as low pay.
        </p>
        {TERMS.map((term) => (
          <RateRow
            key={term}
            term={term}
            draft={draft}
            error={errors[`rate_floors.${term}`]}
            onChange={(row) => set({ rates: { ...draft.rates, [term]: row } })}
          />
        ))}
      </fieldset>
      <TagInput
        label="Skills"
        addLabel="Add a skill"
        values={draft.skills ?? []}
        max={100}
        error={errors.skills}
        onChange={(skills) => set({ skills })}
      />
      <div className="flex flex-wrap items-center gap-3">
        <PrimaryButton type="submit" disabled={saving}>
          {saving ? "Saving…" : "Save preferences"}
        </PrimaryButton>
        <output>{status}</output>
      </div>
    </form>
  );
}
