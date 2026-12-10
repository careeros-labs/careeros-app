import type { MailMessageDetailOut } from "@careeros/api-client";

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

export function DealFacts({ mail }: { mail: MailMessageDetailOut }) {
  const rows = dealRows(mail);
  if (rows.length === 0) return null;
  return (
    <section aria-label="Deal facts" className="flex flex-col gap-2 rounded-card bg-soft p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h3 className="text-small font-semibold uppercase tracking-wide text-muted">Deal facts</h3>
        <p className="text-small text-muted">Read from the mail. Check before you act.</p>
      </div>
      <dl className="flex flex-col">
        {rows.map(([label, value]) => (
          <div
            key={label}
            className="grid grid-cols-[6rem_minmax(0,1fr)] items-baseline gap-x-3 border-t border-line py-2 first:border-t-0 md:grid-cols-[7rem_minmax(0,1fr)_auto]"
          >
            <dt className="text-small text-muted">{label}</dt>
            <dd className="font-semibold">
              <bdi>{value}</bdi>
            </dd>
            {/* Read by rules from the mail: a reading, so never "Sure". */}
            <dd className="col-start-2 text-small text-muted md:col-start-auto">
              {certaintyWord("fact")}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
