import type { DealFactOut, MailMessageDetailOut } from "@careeros/api-client";

import { certaintyWord } from "../../components/truth-tag";
import { TAX_TERM_LABELS } from "../../lib/job-labels";
import { formatPay } from "../jobs/format";

/** What the vendor reader found, row by row. A row the API did not return is left out, never guessed. */
export function dealRows(
  mail: Pick<MailMessageDetailOut, "kind" | "understood">,
): [string, string][] {
  const facts = mail.understood;
  if (mail.kind !== "vendor_requirement" || !facts) return [];
  const terms = (facts.tax_terms.value ?? []).map((t) => TAX_TERM_LABELS[t]).join(" or ");
  const rows: [string, string | null][] = [
    ["Rate", facts.pay?.min || facts.pay?.max ? formatPay(facts.pay) : null],
    ["Tax terms", terms || null],
    ["End client", facts.end_client?.value ?? null],
  ];
  return rows.filter((row): row is [string, string] => row[1] !== null);
}

const FACT_LABELS: Record<DealFactOut["name"], string> = {
  rate: "Rate",
  tax_terms: "Tax terms",
  end_client: "End client",
  location: "Location",
  length: "Length",
  start: "Start",
  ask: "The ask",
};
const CERTAINTY: Record<DealFactOut["certainty"], string> = {
  sure: "Sure",
  fairly_sure: "Fairly sure",
  estimate: "Estimate",
};

type Row = { label: string; value: string; certainty: string; quote?: string };

/** The mail's own deal facts, each with its line and how sure it is (the API sends a fact only
 * with its line); for an older reading without them, the vendor reader's rows. */
function rowsOf(mail: MailMessageDetailOut): Row[] {
  if (mail.deal_facts?.length) {
    return mail.deal_facts.map((f) => ({
      label: FACT_LABELS[f.name],
      value: f.value,
      certainty: CERTAINTY[f.certainty],
      quote: f.quote,
    }));
  }
  // Read by rules from the mail: a reading, so never "Sure".
  return dealRows(mail).map(([label, value]) => ({
    label,
    value,
    certainty: certaintyWord("fact"),
  }));
}

export function DealFacts({ mail }: { mail: MailMessageDetailOut }) {
  const rows = rowsOf(mail);
  if (rows.length === 0) return null;
  return (
    <section aria-label="Deal facts" className="flex flex-col gap-2 rounded-card bg-soft p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h3 className="text-small font-semibold uppercase tracking-wide text-muted">Deal facts</h3>
        <p className="text-small text-muted">Read from the mail. Check before you act.</p>
      </div>
      <dl className="flex flex-col">
        {rows.map((row) => (
          <div
            key={row.label}
            className="grid grid-cols-[6rem_minmax(0,1fr)] items-baseline gap-x-3 border-t border-line py-2 first:border-t-0 md:grid-cols-[7rem_minmax(0,1fr)_auto]"
          >
            <dt className="text-small text-muted">{row.label}</dt>
            <dd className="font-semibold">
              <bdi>{row.value}</bdi>
              {row.quote && (
                <span className="block text-small font-normal text-muted">
                  “<bdi>{row.quote}</bdi>”
                </span>
              )}
            </dd>
            <dd className="col-start-2 text-small text-muted md:col-start-auto">{row.certainty}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
