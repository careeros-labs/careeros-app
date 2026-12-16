import { PreferencesInputWorkStatus, RateFloorInputPeriod } from "@careeros/api-client";
import { type ReactNode, useId } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { Chip } from "../../components/chip";
import { TagInput } from "../../components/tag-input";
import {
  EMPLOYMENT_LABELS,
  type EmploymentType,
  TAX_TERM_LABELS,
  WORK_STATUS_LABELS,
} from "../../lib/job-labels";
import { type Draft, FLOOR_TERMS, TERMS } from "./preferences";

// The preference fields, shared by the Me page and the onboarding steps.
export type FieldProps = {
  draft: Draft;
  errors: Record<string, string>;
  onChange: (changed: Partial<Draft>) => void;
};

type Workplace = NonNullable<Draft["workplace"]>;
export const WORKPLACES: [Workplace | null, string][] = [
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

/** The job types a contractor is offered; the API knows more values, which stay as they were saved. */
export const CONTRACT_JOB_TYPES: EmploymentType[] = [
  "contract",
  "contract_to_hire",
  "full_time",
  "part_time",
];
export const STUDENT_JOB_TYPES: EmploymentType[] = [
  "full_time",
  "internship",
  "part_time",
  "contract",
];
const TAX_PILLS = ["c2c", "w2", "1099"] as const;

const TN_E3 = [
  ["tn", "TN visa"],
  ["e3", "E-3 visa"],
] as const;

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

export function TitlesField({ draft, errors, onChange }: FieldProps) {
  return (
    <TagInput
      label="Job titles"
      addLabel="Add a job title"
      values={draft.titles ?? []}
      max={20}
      error={errors.titles}
      onChange={(titles) => onChange({ titles })}
    />
  );
}

export function PlacesField({ draft, errors, onChange }: FieldProps) {
  return (
    <TagInput
      label="Places"
      addLabel="Add a city or state"
      values={draft.places ?? []}
      max={20}
      error={errors.places}
      onChange={(places) => onChange({ places })}
    />
  );
}

export function SkillsField({ draft, errors, onChange }: FieldProps) {
  return (
    <TagInput
      label="Skills"
      addLabel="Add a skill"
      values={draft.skills ?? []}
      max={100}
      error={errors.skills}
      onChange={(skills) => onChange({ skills })}
    />
  );
}

export function WorkplaceField({ draft, errors, onChange }: FieldProps) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 font-medium">Where you want to work</legend>
      <div className="flex flex-wrap gap-x-4 gap-y-2">
        {WORKPLACES.map(([value, label]) => (
          <label key={label} className="inline-flex min-h-11 items-center gap-2">
            <input
              type="radio"
              name="workplace"
              checked={(draft.workplace ?? null) === value}
              onChange={() => onChange({ workplace: value })}
            />
            {label}
          </label>
        ))}
      </div>
      {errors.workplace && <p className="text-small text-danger">{errors.workplace}</p>}
    </fieldset>
  );
}

export function JobTypesField({
  draft,
  errors,
  onChange,
  choices,
}: FieldProps & { choices: EmploymentType[] }) {
  return (
    <Pills label="Job types" error={errors.employment_types}>
      {choices.map((type) => (
        <Chip
          large
          key={type}
          selected={draft.employment_types?.includes(type) ?? false}
          onClick={() => onChange({ employment_types: toggle(draft.employment_types, type) })}
        >
          {EMPLOYMENT_LABELS[type]}
        </Chip>
      ))}
    </Pills>
  );
}

export function TaxTermsField({ draft, errors, onChange }: FieldProps) {
  return (
    <Pills label="Tax terms" error={errors.tax_terms}>
      {TAX_PILLS.map((term) => (
        <Chip
          large
          key={term}
          selected={draft.tax_terms?.includes(term) ?? false}
          onClick={() => onChange({ tax_terms: toggle(draft.tax_terms, term) })}
        >
          {TAX_TERM_LABELS[term]}
        </Chip>
      ))}
    </Pills>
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
          className="min-h-11 w-32 rounded-full border border-line-strong bg-surface px-3"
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
          className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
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

export function RateFloorsField({ draft, errors, onChange }: FieldProps) {
  return (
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
          onChange={(row) => onChange({ rates: { ...draft.rates, [term]: row } })}
        />
      ))}
    </fieldset>
  );
}

const todayIso = () => new Date().toISOString().slice(0, 10); // UTC, like the API

export function WorkStatusField({
  draft,
  errors,
  onChange,
  onRemove,
  hideRemove = false,
}: FieldProps & { onRemove?: () => void; hideRemove?: boolean }) {
  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="mb-1 font-medium">Work status</legend>
      {!hideRemove && (
        <Link
          to="/me/status"
          className="inline-flex min-h-11 items-center self-start font-medium text-primary underline"
        >
          Your permit dates and days left →
        </Link>
      )}
      {/* CO-PRIV-06: why it is needed and the opt-in come first; the question only after a yes. */}
      <p className="text-small">
        Your work status is sensitive. CareerOS keeps it only to answer forms truthfully and to show
        only jobs you can legally take. It is locked with your own key, never sent to an AI and
        never counted with other people's data. If you say no, CareerOS asks you each time a form
        needs it.
      </p>
      <Checkbox
        label="Yes, CareerOS may keep my work status to answer forms truthfully and to show only jobs I can legally take."
        checked={draft.work_status_consent ?? false}
        error={errors.work_status_consent}
        onChange={(work_status_consent) => onChange({ work_status_consent })}
      />
      {(draft.work_status || draft.work_status_consent) && (
        <label className="flex flex-col gap-1">
          Your work status
          <select
            value={draft.work_status ?? ""}
            onChange={(event) => {
              const status = Object.values(PreferencesInputWorkStatus).find(
                (s) => s === event.target.value,
              );
              onChange(
                status
                  ? {
                      work_status: status,
                      ...(status === "h1b" ? {} : { h1b_last_work_day: null, h1b_i94_end: null }),
                      ...(status === "other" ? {} : { work_status_detail: null }),
                    }
                  : {
                      work_status: null,
                      work_status_consent: false,
                      work_status_detail: null,
                      h1b_last_work_day: null,
                      h1b_i94_end: null,
                    },
              );
            }}
            className="min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3"
          >
            <option value="">Prefer not to say</option>
            {Object.values(PreferencesInputWorkStatus).map((status) => (
              <option key={status} value={status}>
                {WORK_STATUS_LABELS[status]}
              </option>
            ))}
          </select>
        </label>
      )}
      {draft.work_status === "other" && (
        <label className="flex flex-col gap-1">
          Is it a TN or E-3 visa? (optional)
          <select
            value={draft.work_status_detail ?? ""}
            onChange={(e) => {
              const detail = TN_E3.find(([value]) => value === e.target.value)?.[0] ?? null;
              onChange(
                detail
                  ? { work_status_detail: detail }
                  : {
                      work_status_detail: null,
                      h1b_last_work_day: null,
                      h1b_i94_end: null,
                    },
              );
            }}
            className="min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3"
          >
            <option value="">No, or another visa</option>
            {TN_E3.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
      {(draft.work_status === "h1b" ||
        (draft.work_status === "other" && draft.work_status_detail)) && (
        <>
          <label className="flex flex-col gap-1">
            Your last day of work
            <input
              type="date"
              max={todayIso()}
              value={draft.h1b_last_work_day ?? ""}
              onChange={(e) => onChange({ h1b_last_work_day: e.target.value || null })}
              className="min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3"
            />
          </label>
          <label className="flex flex-col gap-1">
            I-94 end date (optional)
            <input
              type="date"
              value={draft.h1b_i94_end ?? ""}
              onChange={(e) => onChange({ h1b_i94_end: e.target.value || null })}
              className="min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3"
            />
          </label>
          <p className="text-small text-muted">
            Only if your job has ended. We count your 60-day grace period from it.
          </p>
        </>
      )}
      {draft.work_status && (
        <>
          {!hideRemove && onRemove && (
            <div className="flex flex-wrap items-center gap-3">
              <SecondaryButton onClick={onRemove}>Remove my work status</SecondaryButton>
              <p className="text-small text-muted">
                This deletes it now, with every earlier version we kept.
              </p>
            </div>
          )}
        </>
      )}
    </fieldset>
  );
}
