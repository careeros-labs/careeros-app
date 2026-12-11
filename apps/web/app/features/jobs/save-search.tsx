import {
  ApiError,
  SavedSearchInFrequency,
  type SearchFilters,
  getListSavedSearchesQueryKey,
  useCreateSavedSearch,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { FREQUENCY_LABELS } from "../../lib/job-labels";
import { type JobFilters, defaultSearchName } from "./filters";

export const ALERT_CAP_REACHED =
  "You have 20 email alerts. Turn one off in Saved searches first, or save without email.";

// The URL never gives null lists, but the search type allows them and a saved search does not.
// shortcut: a saved search keeps no chips (its alerts run without them); add them to the saved
// filters and the alert run together when people ask.
export function savedFilters({
  workplace,
  employment_type,
  tax_terms,
  level,
  // shortcut: a saved search cannot keep "Only watched" yet; add it to saved searches when asked.
  watched: _watched,
  sponsors_visa: _sponsors,
  no_citizenship_required: _citizenship,
  hide_staffing: _staffing,
  hide_ghost: _ghost,
  hide_applied: _applied,
  opt_cpt_ok: _optCpt,
  nonprofit: _nonprofit,
  sort: _sort,
  min_rate: _rate,
  min_rate_unit: _unit,
  // shortcut: the CO-SRCH-01 filters (years, degree, clearance, who posted, city/state/country)
  // are not in saved searches yet; add them to the saved filters and the alert run together.
  max_years: _years,
  max_education: _education,
  no_clearance: _clearance,
  company_kind: _kind,
  city: _city,
  state: _state,
  country: _country,
  hide_unknown: _unknown,
  ...rest
}: JobFilters): SearchFilters {
  return {
    ...rest,
    workplace: workplace ?? undefined,
    employment_type: employment_type ?? undefined,
    tax_terms: tax_terms ?? undefined,
    level: level ?? undefined,
  };
}

const UNSAVED: [keyof JobFilters, string][] = [
  ["max_years", "years"],
  ["max_education", "degree"],
  ["no_clearance", "clearance"],
  ["company_kind", "posted by"],
  ["city", "city"],
  ["state", "state"],
  ["country", "country"],
  ["hide_unknown", "hide unknown"],
];

export function SaveSearch({ filters }: { filters: JobFilters }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  // The form goes away after Cancel or Save, so its button takes the focus back.
  const close = () => {
    setOpen(false);
    toggle.current?.focus();
  };
  const save = useCreateSavedSearch({
    mutation: {
      onSuccess: () => {
        close();
        return queryClient.invalidateQueries({ queryKey: getListSavedSearchesQueryKey() });
      },
    },
  });
  const summary = defaultSearchName(filters);
  const unsaved = UNSAVED.filter(([key]) => {
    const value = filters[key];
    return Array.isArray(value) ? value.length > 0 : value != null;
  }).map(([, word]) => word);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    save.mutate({
      data: {
        name: String(form.get("name")).trim() || summary,
        filters: savedFilters(filters),
        notify: form.get("notify") === "on",
        frequency: Object.values(SavedSearchInFrequency).find((f) => f === form.get("frequency")),
      },
    });
  }

  const capReached = save.error instanceof ApiError && save.error.code === "alert_cap_reached";
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <SecondaryButton
          ref={toggle}
          aria-expanded={open}
          onClick={() => {
            save.reset();
            setOpen(!open);
          }}
        >
          Save this search
        </SecondaryButton>
        {unsaved.length > 0 && (
          <span className="text-small text-muted">
            These filters are not saved yet: {unsaved.join(", ")}.
          </span>
        )}
        {save.isSuccess && (
          <output>
            Saved.{" "}
            <Link to="/saved-searches" className="text-primary underline">
              See your saved searches
            </Link>
          </output>
        )}
      </div>
      {open && (
        // The key gives a fresh default name when the filters change while the form is open.
        <form
          key={summary}
          onSubmit={submit}
          className="flex max-w-xl flex-col gap-3 rounded-2xl border border-line bg-surface p-4"
        >
          <label className="flex flex-col gap-1">
            <span className="font-medium">Name</span>
            <input
              name="name"
              required
              maxLength={100}
              defaultValue={summary}
              className="min-h-11 rounded-xl border border-line-strong bg-surface px-3"
            />
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" name="notify" className="size-6" />
            Email me new jobs that match
          </label>
          <label className="flex items-center gap-2">
            How often
            <select
              name="frequency"
              className="min-h-11 rounded-xl border border-line-strong bg-surface px-3"
            >
              {Object.values(SavedSearchInFrequency).map((frequency) => (
                <option key={frequency} value={frequency}>
                  {FREQUENCY_LABELS[frequency]}
                </option>
              ))}
            </select>
          </label>
          {save.isError && (
            <p role="alert">{capReached ? ALERT_CAP_REACHED : "Could not save. Try again."}</p>
          )}
          <div className="flex gap-2">
            <PrimaryButton type="submit" busy={save.isPending}>
              Save
            </PrimaryButton>
            <SecondaryButton onClick={close}>Cancel</SecondaryButton>
          </div>
        </form>
      )}
    </div>
  );
}
