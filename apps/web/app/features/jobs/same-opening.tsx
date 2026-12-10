import type { JobDetail, Money, OpeningCopyOut, PayOut } from "@careeros/api-client";
import { Link } from "react-router";

import { TAX_TERM_LABELS } from "../../lib/job-labels";
import { formatPay, moneyPer } from "./format";
import { arrivedAgo } from "./from-mail";
import { ScrollBox } from "../../components/scroll-box";

const SOURCE: Record<OpeningCopyOut["source_kind"], string> = {
  vendor_mail: "Vendor mail",
  job_board: "Job board alert",
  company_site: "Company site",
};

export type HourlyRange = { low: Money; high: Money; sources: number };

/** Lowest and highest hourly amount per currency, when 2 or more sources state one. Other periods
 *  are never turned into hourly, and an amount without a known currency is left out. */
export function hourlyRange(pays: (PayOut | null)[]): HourlyRange[] {
  const groups = new Map<string, HourlyRange>();
  for (const pay of pays) {
    const amounts = [pay?.min, pay?.max].filter(
      (m): m is Money => !!m && m.period === "hour" && m.currency !== "unknown",
    );
    const first = amounts[0];
    if (!first) continue;
    const group = groups.get(first.currency) ?? { low: first, high: first, sources: 0 };
    for (const m of amounts.filter((a) => a.currency === first.currency)) {
      if (Number(m.amount) < Number(group.low.amount)) group.low = m;
      if (Number(m.amount) > Number(group.high.amount)) group.high = m;
    }
    groups.set(first.currency, { ...group, sources: group.sources + 1 });
  }
  return [...groups.values()].filter((g) => g.sources >= 2);
}

type Row = Omit<OpeningCopyOut, "job_id"> & { job_id: string | null }; // null: this job

function thisJob(job: JobDetail): Row {
  const mail = job.from_mail;
  const kind = mail ? (mail.alert_only ? "job_board" : "vendor_mail") : "company_site";
  return {
    job_id: null,
    match: "req",
    source_kind: kind,
    poster:
      mail?.vendor_names.join(", ") || job.company?.name || job.company_as_given.value || null,
    pay: job.pay,
    tax_terms: job.tax_terms.value ?? [],
    first_seen_at: mail?.first_arrived_at ?? job.first_seen_at,
  };
}

/** "Same opening from 3 sources": this job and its other copies, with the rate each one states.
 *  "Probably the same opening" when every copy is only a likely match. */
export function SameOpening({ job, now }: { job: JobDetail; now: Date }) {
  const copies = job.same_opening ?? [];
  if (!copies.length) return null;
  const rows = [thisJob(job), ...copies];
  // A likely copy is a guess (same title, client and length), so its rate is not compared.
  const ranges = hourlyRange(rows.filter((r) => r.match === "req").map((r) => r.pay));
  const sure = copies.some((c) => c.match === "req");
  return (
    <section aria-labelledby="same-opening" className="rounded-card border border-line p-4">
      <h3 id="same-opening" className="font-semibold">
        {sure ? "Same opening" : "Probably the same opening"} from {rows.length} sources
      </h3>
      {ranges.map(({ low, high, sources }) => (
        <p key={low.currency} className="text-small">
          Hourly rates from {sources} sources: lowest {moneyPer(low)}, highest {moneyPer(high)}
        </p>
      ))}
      <ScrollBox label="Rates for this opening" className="pt-2">
        <table className="w-full text-left text-small">
          <thead className="text-muted">
            <tr>
              <th scope="col">Source</th>
              <th scope="col">Vendor</th>
              <th scope="col">Rate</th>
              <th scope="col">Type</th>
              <th scope="col">First seen</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={`${row.job_id ?? "this"}-${i}`}>
                <th scope="row" className="font-normal">
                  {row.job_id ? (
                    <Link to={`/jobs/${row.job_id}`} className="text-primary underline">
                      {SOURCE[row.source_kind]}
                    </Link>
                  ) : (
                    `${SOURCE[row.source_kind]} (this job)`
                  )}
                  {row.match === "likely" && (
                    <span className="block text-muted">
                      Probably the same opening (same title, client and length)
                    </span>
                  )}
                </th>
                <td>{row.poster ? <bdi>{row.poster}</bdi> : "Not stated"}</td>
                <td>{row.pay?.min || row.pay?.max ? formatPay(row.pay) : "Not stated"}</td>
                <td>
                  {row.tax_terms.length
                    ? row.tax_terms.map((t) => TAX_TERM_LABELS[t]).join(", ")
                    : "Not stated"}
                </td>
                <td>{arrivedAgo(row.first_seen_at, now)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollBox>
    </section>
  );
}
