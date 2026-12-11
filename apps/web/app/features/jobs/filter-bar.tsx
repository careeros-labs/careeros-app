import { PostedWithin } from "@careeros/api-client";
import { type ReactNode, useId, useState } from "react";

import { Chip } from "../../components/chip";
import { SafeLink } from "../../lib/safe-link";
import { useDebouncedText } from "../../lib/use-debounced-text";
import { useDefaultProfile } from "../../lib/default-profile";
import {
  CHIPS,
  COMPANY_KIND_LABELS,
  EDUCATION_LABELS,
  type Education,
  type ChipKey,
  ENTRY_LEVELS,
  type Floor,
  type JobFilters,
  myFloor,
  rateText,
  SORT_LABELS,
  SORTS,
  toggleValue,
} from "./filters";
import {
  EMPLOYMENT_LABELS,
  type EmploymentType,
  TAX_TERM_LABELS,
  type TaxTerm,
  WORKPLACE_LABELS,
  type Workplace,
} from "../../lib/job-labels";

const TAX_PILLS: TaxTerm[] = ["c2c", "w2", "1099"];
const EMPLOYMENT_PILLS: EmploymentType[] = ["contract", "contract_to_hire", "full_time"];
// Remote is on the top row; the other places wait in Filters.
const OTHER_PLACES: Workplace[] = ["hybrid", "onsite"];
// CO-LEGAL-02: these read the JOB's own words, never who the person is.
const TERM_CHIPS: ChipKey[] = [
  "sponsors_visa",
  "no_citizenship_required",
  "opt_cpt_ok",
  "nonprofit",
];
const HIDE_CHIPS: ChipKey[] = ["hide_staffing", "hide_ghost", "hide_applied"];
const HIDE_WORDS: Record<string, string> = {
  hide_staffing: "Staffing agencies",
  hide_ghost: "Likely ghost jobs",
  hide_applied: "Jobs I applied to",
};
const PILL_WORDS: Record<string, string> = {
  sponsors_visa: "Sponsors visas",
  no_citizenship_required: "No citizenship needed",
  hide_staffing: "Hide staffing agencies",
  hide_ghost: "Hide likely ghost jobs",
  hide_applied: "Hide jobs I applied to",
};

const PLACE_PARTS = [
  ["city", "City"],
  ["state", "State"],
  ["country", "Country"],
] as const;
const YEAR_CHOICES = [1, 2, 3, 5, 8, 10];

type Pill = { label: string; remove: JobFilters };

function onFloor(f: JobFilters, floor?: Floor): boolean {
  return (
    Boolean(floor) &&
    Number(floor?.amount) === f.min_rate &&
    floor?.period === (f.min_rate_unit ?? "hour")
  );
}

/** Every filter that lives in Filters and is on, each with the change that turns it off. */
function activePills(f: JobFilters, lead: "tax" | "level", floor?: Floor): Pill[] {
  const pills: Pill[] = [];
  // The chip that is not on this person's top row still shows when it is on.
  if (lead === "tax" && f.level?.length) {
    pills.push({ label: "Entry level", remove: { level: undefined } });
  }
  if (lead === "level") {
    for (const term of f.tax_terms ?? []) {
      pills.push({
        label: TAX_TERM_LABELS[term],
        remove: { tax_terms: f.tax_terms?.filter((t) => t !== term) },
      });
    }
  }
  for (const type of f.employment_type ?? []) {
    pills.push({
      label: EMPLOYMENT_LABELS[type],
      remove: { employment_type: f.employment_type?.filter((t) => t !== type) },
    });
  }
  for (const place of (f.workplace ?? []).filter((p) => OTHER_PLACES.includes(p))) {
    pills.push({
      label: WORKPLACE_LABELS[place],
      remove: { workplace: f.workplace?.filter((p) => p !== place) },
    });
  }
  if (f.watched) pills.push({ label: "Only watched", remove: { watched: undefined } });
  for (const key of [...TERM_CHIPS, ...HIDE_CHIPS]) {
    if (f[key]) pills.push({ label: PILL_WORDS[key] ?? CHIPS[key], remove: { [key]: undefined } });
  }
  if (f.max_years !== undefined) {
    pills.push({ label: `Up to ${f.max_years} years`, remove: { max_years: undefined } });
  }
  if (f.max_education) {
    pills.push({
      label: `Degree up to ${EDUCATION_LABELS[f.max_education]}`,
      remove: { max_education: undefined },
    });
  }
  if (f.no_clearance)
    pills.push({ label: "No clearance needed", remove: { no_clearance: undefined } });
  for (const kind of f.company_kind ?? []) {
    pills.push({
      label: COMPANY_KIND_LABELS[kind as keyof typeof COMPANY_KIND_LABELS] ?? kind,
      remove: { company_kind: f.company_kind?.filter((k) => k !== kind) },
    });
  }
  for (const [key, label] of PLACE_PARTS) {
    if (f[key]) pills.push({ label: `${label} ${f[key]}`, remove: { [key]: undefined } });
  }
  if (f.hide_unknown) {
    pills.push({ label: "Hide jobs that do not say", remove: { hide_unknown: undefined } });
  }
  if (f.location) pills.push({ label: `Near ${f.location}`, remove: { location: undefined } });
  if (f.min_rate && !onFloor(f, floor)) {
    pills.push({
      label: `Above ${rateText(f.min_rate, f.min_rate_unit ?? "hour")}`,
      remove: { min_rate: undefined, min_rate_unit: undefined },
    });
  }
  if (f.sort) pills.push({ label: SORT_LABELS[f.sort], remove: { sort: undefined } });
  return pills;
}

function Group({ label, children }: { label: string; children: ReactNode }) {
  return (
    <fieldset className="flex shrink-0 flex-wrap items-center gap-1.5">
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
      className="min-h-11 w-40 shrink-0 rounded-full border border-line-strong bg-surface px-3"
    />
  );
}

function PlaceField({
  part,
  label,
  value,
  onChange,
}: {
  part: "city" | "state" | "country";
  label: string;
  value: string;
  onChange: (changed: JobFilters) => void;
}) {
  const { text, type } = useDebouncedText(value, (next) =>
    onChange({ [part]: next.trim() || undefined }),
  );
  return (
    <input
      type="text"
      aria-label={label}
      placeholder={label}
      maxLength={60}
      value={text}
      onChange={(event) => type(event.target.value)}
      className="min-h-11 w-32 shrink-0 rounded-full border border-line-strong bg-surface px-3"
    />
  );
}

function MinPay({ filters, onChange }: FilterBarProps) {
  const { preferences } = useDefaultProfile();
  const { text, type } = useDebouncedText(String(filters.min_rate ?? ""), (value) =>
    onChange({ min_rate: Number(value) > 0 ? Number(value) : undefined }),
  );
  const floor = myFloor(preferences.data?.rate_floors ?? [], filters.tax_terms);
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
          className="min-h-11 w-24 rounded-full border border-line-strong bg-surface px-3"
        />
      </span>
      <select
        aria-label="Pay unit"
        value={filters.min_rate_unit ?? "hour"}
        onChange={(event) =>
          onChange({ min_rate_unit: event.target.value === "year" ? "year" : undefined })
        }
        className="min-h-11 rounded-full border border-line-strong bg-surface px-2"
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
type FilterBarProps = {
  filters: JobFilters;
  onChange: (changed: JobFilters) => void;
  // The one chip that follows the person: tax terms for contract work, Entry level for students.
  lead?: "tax" | "level";
  // The person's saved floor: "Above my floor" on the top row only when there is one.
  floor?: Floor;
  // Chips that lead the quick row (Contract only / All), so they cost no extra row on a phone.
  toggle?: ReactNode;
};

/** Research/10: a short top row (the person's chip, Remote, Posted within, Filters (n)), the
 * rest in Filters, and every filter that is on as a pill that removes it. */
export function FilterBar({ filters, onChange, lead = "tax", floor, toggle }: FilterBarProps) {
  const [open, setOpen] = useState(false);
  const moreId = useId();
  const { tax_terms, workplace, posted_within } = filters;
  const pills = activePills(filters, lead, floor);
  const floorOn = onFloor(filters, floor);
  const entry = Boolean(filters.level?.length);
  return (
    <div className="flex flex-col gap-2 lg:py-1">
      {/* On a phone the quick filters are one row that scrolls sideways; py-1 keeps focus rings. */}
      <fieldset className="flex min-w-0 items-center gap-1.5 overflow-x-auto py-1 *:shrink-0 lg:flex-wrap lg:overflow-visible">
        <legend className="sr-only">Quick filters</legend>
        {toggle}
        {/* A disclosure, not a toggle: it opens the rest of the filters below. */}
        <button
          type="button"
          aria-expanded={open}
          aria-controls={moreId}
          onClick={() => setOpen(!open)}
          className="inline-flex min-h-11 items-center gap-1.5 rounded-full border border-line-strong px-3 font-medium text-ink hover:bg-soft"
        >
          {pills.length > 0 ? `Filters (${pills.length})` : "Filters"}
        </button>
        {lead === "tax" ? (
          TAX_PILLS.map((term) => (
            <Chip
              key={term}
              selected={tax_terms?.includes(term) ?? false}
              onClick={() => onChange({ tax_terms: toggleValue(tax_terms, term) })}
            >
              {TAX_TERM_LABELS[term]}
            </Chip>
          ))
        ) : (
          <Chip
            selected={entry}
            onClick={() => onChange({ level: entry ? undefined : ENTRY_LEVELS })}
          >
            Entry level
          </Chip>
        )}
        <Chip
          selected={workplace?.includes("remote") ?? false}
          onClick={() => onChange({ workplace: toggleValue(workplace, "remote") })}
        >
          {WORKPLACE_LABELS.remote}
        </Chip>
        {floor && (
          <Chip
            selected={floorOn}
            onClick={() =>
              onChange(
                floorOn
                  ? { min_rate: undefined, min_rate_unit: undefined }
                  : {
                      min_rate: Number(floor.amount),
                      min_rate_unit: floor.period === "year" ? "year" : undefined,
                    },
              )
            }
          >
            {`Above my floor (${rateText(floor.amount, floor.period)})`}
          </Chip>
        )}
        <select
          aria-label="Posted within"
          value={posted_within ?? ""}
          onChange={(event) =>
            onChange({
              posted_within: Object.values(PostedWithin).find(
                (d) => String(d) === event.target.value,
              ),
            })
          }
          className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
        >
          <option value="">Posted any time</option>
          {Object.values(PostedWithin).map((days) => (
            <option key={days} value={days}>
              {days === 1 ? "Posted in the last day" : `Posted in the last ${days} days`}
            </option>
          ))}
        </select>
      </fieldset>
      {pills.length > 0 && (
        <ul aria-label="Active filters" className="flex flex-wrap gap-1.5">
          {pills.map((pill) => (
            <li
              key={pill.label}
              className="inline-flex items-center gap-1 rounded-full bg-soft px-3 py-1 text-small"
            >
              {pill.label}
              <button
                type="button"
                aria-label={`Remove ${pill.label}`}
                onClick={() => onChange(pill.remove)}
                className="min-h-6 min-w-6"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}
      {open && (
        <section
          id={moreId}
          aria-label="More filters"
          className="flex flex-col gap-3 rounded-card border border-line p-3"
        >
          <Group label="Job type">
            {EMPLOYMENT_PILLS.map((type) => (
              <Chip
                key={type}
                selected={filters.employment_type?.includes(type) ?? false}
                onClick={() =>
                  onChange({ employment_type: toggleValue(filters.employment_type, type) })
                }
              >
                {EMPLOYMENT_LABELS[type]}
              </Chip>
            ))}
          </Group>
          <Group label="Workplace">
            {OTHER_PLACES.map((place) => (
              <Chip
                key={place}
                selected={workplace?.includes(place) ?? false}
                onClick={() => onChange({ workplace: toggleValue(workplace, place) })}
              >
                {WORKPLACE_LABELS[place]}
              </Chip>
            ))}
          </Group>
          {lead === "level" && (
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
          )}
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
                describedBy={key === "no_citizenship_required" ? "citizens-only-note" : undefined}
                onClick={() => onChange({ [key]: filters[key] ? undefined : true })}
              >
                {CHIPS[key]}
              </Chip>
            ))}
          </Group>
          <p id="citizens-only-note" className="basis-full text-small text-muted">
            Jobs that say citizens only (this may be unlawful unless required by law).{" "}
            <SafeLink href="https://www.justice.gov/crt/employer-information">DOJ IER</SafeLink>
          </p>
          <Group label="Job asks for">
            <select
              aria-label="Years of experience up to"
              value={filters.max_years ?? ""}
              onChange={(event) =>
                onChange({ max_years: event.target.value ? Number(event.target.value) : undefined })
              }
              className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
            >
              <option value="">Any years of experience</option>
              {YEAR_CHOICES.map((years) => (
                <option key={years} value={years}>
                  {`Up to ${years} ${years === 1 ? "year" : "years"}`}
                </option>
              ))}
            </select>
            <select
              aria-label="Degree asked up to"
              value={filters.max_education ?? ""}
              onChange={(event) =>
                onChange({
                  max_education: (event.target.value || undefined) as Education | undefined,
                })
              }
              className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
            >
              <option value="">Any degree</option>
              {Object.entries(EDUCATION_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {`Degree up to ${label}`}
                </option>
              ))}
            </select>
            <Chip
              selected={filters.no_clearance ?? false}
              onClick={() => onChange({ no_clearance: filters.no_clearance ? undefined : true })}
            >
              No clearance needed
            </Chip>
          </Group>
          <Group label="Posted by">
            {Object.entries(COMPANY_KIND_LABELS).map(([kind, label]) => {
              const kinds = filters.company_kind as string[] | null | undefined;
              return (
                <Chip
                  key={kind}
                  selected={kinds?.includes(kind) ?? false}
                  onClick={() =>
                    onChange({
                      company_kind: toggleValue(kinds, kind) as JobFilters["company_kind"],
                    })
                  }
                >
                  {label}
                </Chip>
              );
            })}
          </Group>
          <Group label="Place">
            {PLACE_PARTS.map(([part, label]) => (
              <PlaceField
                key={part}
                part={part}
                label={label}
                value={filters[part] ?? ""}
                onChange={onChange}
              />
            ))}
          </Group>
          <Group label="Jobs that do not say">
            <Chip
              selected={filters.hide_unknown ?? false}
              onClick={() => onChange({ hide_unknown: filters.hide_unknown ? undefined : true })}
            >
              Hide jobs that do not say
            </Chip>
            <span className="text-small text-muted">
              A job that does not say its years, degree, poster or place stays in the list unless
              you tick this.
            </span>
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
            <Chip
              kind="choice"
              selected={!filters.sort}
              onClick={() => onChange({ sort: undefined })}
            >
              Newest first
            </Chip>
            {SORTS.map((sort) => (
              <Chip
                key={sort}
                kind="choice"
                selected={filters.sort === sort}
                onClick={() => onChange({ sort })}
              >
                {SORT_LABELS[sort]}
              </Chip>
            ))}
          </Group>
          <LocationField
            value={filters.location ?? ""}
            onChange={(location) => onChange({ location })}
          />
        </section>
      )}
    </div>
  );
}
