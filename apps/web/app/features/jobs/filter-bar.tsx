import { PostedWithin } from "@careeros/api-client";
import type { ReactNode } from "react";

import { Chip } from "../../components/chip";
import { useDebouncedText } from "../../lib/use-debounced-text";
import { type JobFilters, toggleValue } from "./filters";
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
      <Chip
        selected={filters.watched ?? false}
        onClick={() => onChange({ watched: !filters.watched || undefined })}
      >
        Only watched
      </Chip>
      <LocationField
        value={filters.location ?? ""}
        onChange={(location) => onChange({ location })}
      />
    </div>
  );
}
