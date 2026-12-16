import {
  ApiError,
  type PreferencesInput,
  type PreferencesOutput,
  type RateFloorInputPeriod,
  RateFloorInputTaxTerm,
} from "@careeros/api-client";

type FloorTerm = RateFloorInputTaxTerm;
type RateRow = { amount: string; period: RateFloorInputPeriod };

// One floor per tax term; full-time pay is usually yearly, contract pay hourly.
export const FLOOR_TERMS: Record<FloorTerm, { label: string; period: RateFloorInputPeriod }> = {
  c2c: { label: "C2C", period: "hour" },
  w2: { label: "W2", period: "hour" },
  "1099": { label: "1099", period: "hour" },
  full_time: { label: "Full-time", period: "year" },
};
export const TERMS = Object.values(RateFloorInputTaxTerm);

export type Draft = Omit<PreferencesInput, "rate_floors"> & { rates: Record<FloorTerm, RateRow> };

export const EMPTY_PREFERENCES: PreferencesOutput = {
  titles: [],
  places: [],
  workplace: null,
  employment_types: [],
  tax_terms: [],
  rate_floors: [],
  skills: [],
  industries: [],
  company_types: [],
};

export function toDraft({ rate_floors = [], ...rest }: PreferencesOutput): Draft {
  const row = (term: FloorTerm): RateRow => {
    const floor = rate_floors.find((f) => f.tax_term === term);
    return { amount: floor?.amount ?? "", period: floor?.period ?? FLOOR_TERMS[term].period };
  };
  return {
    ...rest,
    rates: { c2c: row("c2c"), w2: row("w2"), "1099": row("1099"), full_time: row("full_time") },
  };
}

/** The body for putPreferences. Money stays a decimal string; an empty amount means no floor. */
export function toInput({ rates, ...rest }: Draft): PreferencesInput {
  const rate_floors = TERMS.filter((term) => rates[term].amount.trim()).map((term) => ({
    tax_term: term,
    amount: rates[term].amount.trim(),
    currency: "USD",
    period: rates[term].period,
  }));
  return { ...rest, rate_floors };
}

const AMOUNT = /^\d{1,10}(\.\d{1,2})?$/;

export const FIX_MESSAGE = "Some answers need a fix. See the notes below each one.";
export const STATUS_NOTES = {
  work_status_consent: 'Tick this box to save your work status, or choose "Prefer not to say".',
};

/** Errors the browser can find before sending, keyed like the server's ("rate_floors.c2c"). */
export function checkDraft(draft: Draft): Record<string, string> {
  const errors: Record<string, string> = {};
  if (draft.work_status && !draft.work_status_consent) {
    errors.work_status_consent = STATUS_NOTES.work_status_consent;
  }
  for (const term of TERMS) {
    const amount = draft.rates[term].amount.trim();
    if (amount && (!AMOUNT.test(amount) || !/[1-9]/.test(amount))) {
      errors[`rate_floors.${term}`] = "Use a number like 65 or 65.50.";
    }
  }
  return errors;
}

type FieldProblem = { loc?: unknown; msg?: unknown };

/** The server's 422 errors keyed by field, so each shows next to its own input. A coded error
 * (consent_required, url_not_allowed) names one field in details.field and gets its text from notes. */
export function fieldErrors(
  error: unknown,
  sent: Pick<PreferencesInput, "rate_floors">,
  notes: Record<string, string> = {},
): Record<string, string> {
  if (!(error instanceof ApiError) || error.status !== 422) return {};
  // shape from the API's error handler
  const details = error.details as { fields?: FieldProblem[]; field?: unknown } | undefined;
  const named = details?.field;
  if (typeof named === "string") return { [named]: notes[named] ?? "Check this answer." };
  const errors: Record<string, string> = {};
  for (const { loc, msg } of details?.fields ?? []) {
    if (!Array.isArray(loc) || typeof msg !== "string") continue;
    const [, field, index] = loc;
    const floor =
      field === "rate_floors" && typeof index === "number" ? sent.rate_floors?.[index] : undefined;
    errors[floor ? `rate_floors.${floor.tax_term}` : String(field)] = msg;
  }
  return errors;
}
