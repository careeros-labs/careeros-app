import { PostedWithin } from "@careeros/api-client";
import type { ReactNode } from "react";

import { Chip } from "../../components/chip";
import { SafeLink } from "../../lib/safe-link";
import { useDebouncedText } from "../../lib/use-debounced-text";
import { useDefaultProfile } from "../../lib/default-profile";
import { CHIPS, type ChipKey, type JobFilters, rateText, toggleValue } from "./filters";
import {
  EMPLOYMENT_LABELS,
  type EmploymentType,
  TAX_TERM_LABELS,
  type TaxTerm,
  WORKPLACE_LABELS,
  type Workplace,
} from "../../lib/job-labels";

// The pills shown; the rest of each list waits for the "More filters" drawer.
const TAX_PILLS: TaxTerm[] = ["c2c", "w2", "1099"];
const EMPLOYMENT_PILLS: EmploymentType[] = ["contract", "contract_to_hire", "full_time"];
const WORKPLACE_PILLS: Workplace[] = ["remote", "hybrid", "onsite"];
// CO-LEGAL-02: these read the JOB's own words, never who the person is.
const TERM_CHIPS: ChipKey[] = ["sponsors_visa", "no_citizenship_required"];
const HIDE_CHIPS: ChipKey[] = ["hide_staffing", "hide_ghost", "hide_applied"];
const HIDE_WORDS: Record<string, string> = {
  hide_staffing: "Staffing agencies",
  hide_ghost: "Likely ghost jobs",
  hide_applied: "Jobs I applied to",
};

function Group({ label, children }: { label: string; children: ReactNode }) {
  return (
    <fieldset className="flex shrink-0 items-center gap-1.5">
      <legend className="float-left mr-1 text-small text-muted">{label}</legend>
      {children}
    </fieldset>
  );
}

function LocationField({ value, onChange }: { value: string; onChange: (text: string) => void }) {
  const { text, type } = useDebouncedText(value, onChange);
  return (
    <input
      type="text"
      aria-label="Location"
      placeholder="City or state"
      value={text}
      onChange={(event) => type(event.target.value)}
      className="min-h-8 w-40 shrink-0 rounded-full border border-line-strong bg-surface px-3"
    />
  );
}

function MinPay({ filters, onChange }: FilterBarProps) {
  const { preferences } = useDefaultProfile();
  const { text, type } = useDebouncedText(String(filters.min_rate ?? ""), (value) =>
    onChange({ min_rate: Number(value) > 0 ? Number(value) : undefined }),
  );
  // The person's own floor for the first tax type chosen (else the first floor), per hour or year.
  const floors = (preferences.data?.rate_floors ?? []).filter(
    (f) => f.period === "hour" || f.period === "year",
  );
  const floor = floors.find((f) => f.tax_term === filters.tax_terms?.[0]) ?? floors[0];
  return (
    <Group label="Min pay">
      <span className="flex items-center gap-1">
        $
        <input
          type="number"
          aria-label="Minimum pay"
          min={1}
          value={text}
          onChange={(event) => type(event.target.value)}
          className="min-h-8 w-24 rounded-full border border-line-strong bg-surface px-3"
        />
      </span>
      <select
        aria-label="Pay unit"
        value={filters.min_rate_unit ?? "hour"}
        onChange={(event) =>
          onChange({ min_rate_unit: event.target.value === "year" ? "year" : undefined })
        }
        className="min-h-8 rounded-full border border-line-strong bg-surface px-2"
      >
        <option value="hour">per hour</option>
        <option value="year">per year</option>
      </select>
      {floor && (
        <Chip
          selected={
            Number(floor.amount) === filters.min_rate &&
            floor.period === (filters.min_rate_unit ?? "hour")
          }
          onClick={() =>
            onChange({
              min_rate: Number(floor.amount),
              min_rate_unit: floor.period === "year" ? "year" : undefined,
            })
          }
        >
          My floor {rateText(floor.amount, floor.period)}
        </Chip>
      )}
    </Group>
  );
}

// onChange gets only the changed filters, so a late debounced edit never undoes a newer click.
type FilterBarProps = { filters: JobFilters; onChange: (changed: JobFilters) => void };

// One row of toggle pills; on a phone it scrolls sideways instead of pushing the jobs down.
export function FilterBar({ filters, onChange }: FilterBarProps) {
  const { tax_terms, employment_type, workplace, posted_within } = filters;
  return (
    <div className="flex gap-4 overflow-x-auto py-1 md:flex-wrap">
      <Group label="Contract">
        {TAX_PILLS.map((term) => (
          <Chip
            key={term}
            selected={tax_terms?.includes(term) ?? false}
            onClick={() => onChange({ tax_terms: toggleValue(tax_terms, term) })}
          >
            {TAX_TERM_LABELS[term]}
          </Chip>
        ))}
      </Group>
      <Group label="Job type">
        {EMPLOYMENT_PILLS.map((type) => (
          <Chip
            key={type}
            selected={employment_type?.includes(type) ?? false}
            onClick={() => onChange({ employment_type: toggleValue(employment_type, type) })}
          >
            {EMPLOYMENT_LABELS[type]}
          </Chip>
        ))}
      </Group>
      <Group label="Workplace">
        {WORKPLACE_PILLS.map((place) => (
          <Chip
            key={place}
            selected={workplace?.includes(place) ?? false}
            onClick={() => onChange({ workplace: toggleValue(workplace, place) })}
          >
            {WORKPLACE_LABELS[place]}
          </Chip>
        ))}
      </Group>
      <Group label="Posted within">
        {Object.values(PostedWithin).map((days) => (
          <Chip
            key={days}
            selected={posted_within === days}
            onClick={() => onChange({ posted_within: posted_within === days ? undefined : days })}
          >
            {days === 1 ? "1 day" : `${days} days`}
          </Chip>
        ))}
      </Group>
      <MinPay filters={filters} onChange={onChange} />
      <Chip
        selected={filters.watched ?? false}
        onClick={() => onChange({ watched: !filters.watched || undefined })}
      >
        Only watched
      </Chip>
      <Group label="Job terms">
        {TERM_CHIPS.map((key) => (
          <Chip
            key={key}
            selected={filters[key] ?? false}
            onClick={() => onChange({ [key]: filters[key] ? undefined : true })}
          >
            {CHIPS[key]}
          </Chip>
        ))}
      </Group>
      <Group label="Hide">
        {HIDE_CHIPS.map((key) => (
          <Chip
            key={key}
            selected={filters[key] ?? false}
            onClick={() => onChange({ [key]: filters[key] ? undefined : true })}
          >
            {HIDE_WORDS[key]}
          </Chip>
        ))}
      </Group>
      {/* CO-ING-06: the quality number orders the list; it is never shown. */}
      <Group label="Sort">
        <Chip kind="choice" selected={!filters.sort} onClick={() => onChange({ sort: undefined })}>
          Newest first
        </Chip>
        <Chip
          kind="choice"
          selected={filters.sort === "quality"}
          onClick={() => onChange({ sort: "quality" })}
        >
          Best quality first
        </Chip>
      </Group>
      <LocationField
        value={filters.location ?? ""}
        onChange={(location) => onChange({ location })}
      />
      {filters.no_citizenship_required && (
        <p className="basis-full text-small text-muted">
          A job that says &quot;citizens only&quot; may be unlawful unless a law requires it.{" "}
          <SafeLink href="https://www.justice.gov/crt/immigrant-and-employee-rights-section">
            Your rights (US Department of Justice)
          </SafeLink>
        </p>
      )}
    </div>
  );
}
