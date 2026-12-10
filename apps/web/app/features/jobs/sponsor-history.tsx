import type { JobDetail, PreferencesOutput } from "@careeros/api-client";

import { useDefaultProfile } from "../../lib/default-profile";

// Work statuses that need an employer to sponsor them. For a green card holder or a citizen
// sponsor history is noise, so it stays hidden.
const NEEDS_SPONSOR = new Set<PreferencesOutput["work_status"]>([
  "h1b",
  "opt",
  "stem_opt",
  "h4_ead",
  "other",
]);
const day = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });
const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The employer's H-1B filings (public Labor Department data), shown only to someone whose saved
 * work status needs sponsorship. Counts with their source and date; never a grade. */
export function SponsorHistory({ history }: { history: JobDetail["sponsor_history"] }) {
  const { preferences } = useDefaultProfile();
  if (!history || !NEEDS_SPONSOR.has(preferences.data?.work_status ?? null)) return null;
  return (
    <section aria-labelledby="sponsor-history" className="rounded-card border border-line p-4">
      <h3 id="sponsor-history" className="font-semibold">
        H-1B filing history
      </h3>
      <ul className="my-2">
        {history.years.map((y) => (
          <li key={y.fiscal_year}>
            FY{y.fiscal_year}: {count(y.filings, "LCA", "LCAs")} filed, {y.certified} certified,{" "}
            {count(y.new_positions, "new position", "new positions")} requested
          </li>
        ))}
      </ul>
      <p className="text-small text-muted">
        Filed as <bdi>{history.legal_name}</bdi>. Source: {history.source}, as of{" "}
        {day.format(new Date(history.as_of))}.
      </p>
      <p className="text-small">{history.note}</p>
    </section>
  );
}
