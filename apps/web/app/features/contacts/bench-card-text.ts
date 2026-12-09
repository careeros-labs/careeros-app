import type { ContactDetails, PreferencesOutput, RateFloorOutput } from "@careeros/api-client";

import { EMPLOYMENT_LABELS, TAX_TERM_LABELS, WORK_STATUS_LABELS } from "../../lib/job-labels";

export type BenchCardInput = {
  details: ContactDetails | null;
  preferences: PreferencesOutput | null;
  accountName: string | null;
  showWorkStatus: boolean;
  available: string;
  earlierRoles: string;
};

const TOP_SKILLS = 6;
const LAST_ROLES = 3;
const PERIOD: Record<RateFloorOutput["period"], string> = {
  hour: "/hr",
  day: "/day",
  week: "/week",
  month: "/month",
  year: "/yr",
  unknown: "",
};

function rateText(floor: RateFloorOutput): string {
  const term =
    floor.tax_term === "full_time" ? EMPLOYMENT_LABELS.full_time : TAX_TERM_LABELS[floor.tax_term];
  const money = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: floor.currency,
    trailingZeroDisplay: "stripIfInteger",
  });
  // A decimal string from the API, so no float rounding is involved.
  const amount = money.format(floor.amount as Intl.StringNumericLiteral);
  return `${amount}${PERIOD[floor.period]} ${term}`;
}

/**
 * The card a vendor reads, from saved facts only; a line with no value is left out. The work
 * status shows only when the person says so, and only their own saved word.
 * Ported from careeros inbox/calls.py (availability_draft).
 */
export function benchCardText(input: BenchCardInput): string {
  const { details, preferences } = input;
  const fullName = [details?.first_name, details?.last_name].filter(Boolean).join(" ");
  const name = fullName || input.accountName || "";
  const title = details?.current_title ?? preferences?.titles?.[0] ?? "";
  const place = [details?.city, details?.state].filter(Boolean).join(", ");
  const status = preferences?.work_status;
  const current =
    details?.current_title && details.current_company
      ? [`${details.current_title} at ${details.current_company} (current)`]
      : [];
  const earlier = input.earlierRoles
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  const roles = [...current, ...earlier].slice(0, LAST_ROLES);
  const lines: [string, string][] = [
    ["Location", place],
    ["Work status", input.showWorkStatus && status ? WORK_STATUS_LABELS[status] : ""],
    ["Rate", (preferences?.rate_floors ?? []).map(rateText).join(" · ")],
    ["Available", input.available.trim()],
    ["Experience", details?.years_experience ? `${details.years_experience} years` : ""],
    ["Top skills", (preferences?.skills ?? []).slice(0, TOP_SKILLS).join(", ")],
    ["LinkedIn", details?.linkedin_url ?? ""],
  ];
  const head = [name, title].filter(Boolean).join(" · ");
  return [
    ...(head ? [head] : []),
    ...lines.filter(([, value]) => value).map(([label, value]) => `${label}: ${value}`),
    ...(roles.length ? ["Recent roles:", ...roles.map((role) => `- ${role}`)] : []),
  ].join("\n");
}
