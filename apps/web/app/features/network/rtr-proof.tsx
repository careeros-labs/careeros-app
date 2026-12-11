import { getGetRtrProofUrl, useGetRtr } from "@careeros/api-client";
import { useParams } from "react-router";

import { SecondaryButton } from "../../components/button";
import { STATUS_LABELS, TAX_LABELS, dateText, rateText } from "./words";

// The moment of signing matters in a dispute, so the proof gives the time too, in UTC.
const moment = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
  timeZoneName: "short",
});

/**
 * CO-RTR-04: the signed RTR as CareerOS keeps it, to show or save as a PDF if a second vendor or the
 * client disputes who submitted first. The API lets only notes and a withdrawal change later.
 * shortcut: the vendor's email thread is not attached yet; it needs a mail link on the RTR (backend).
 */
export function RtrProof() {
  const { rtrId = "" } = useParams();
  const rtr = useGetRtr(rtrId);
  if (rtr.isPending) return <p className="p-6 text-muted">Loading…</p>;
  if (rtr.isError) return <p className="p-6">This RTR could not be loaded.</p>;
  const r = rtr.data;
  const rate = r.rate_per_hour
    ? `${rateText(r.rate_per_hour)}${r.tax_term ? ` · ${TAX_LABELS[r.tax_term]}` : ""}`
    : null;
  const facts: [string, string | null][] = [
    ["Role", r.title],
    ["Vendor", r.vendor],
    ["Prime vendor", r.prime_vendor],
    ["End client", r.client_unknown ? "Not named by the vendor" : r.end_client],
    ["Rate", rate],
    ["Ends", dateText(r.expires_on)],
    ["Status", STATUS_LABELS[r.status]],
  ];
  return (
    <main className="mx-auto max-w-2xl p-6 text-ink">
      <title>RTR proof · CareerOS</title>
      <article aria-labelledby="rtr-proof" className="flex flex-col gap-4">
        <h1 id="rtr-proof" className="text-h1 font-semibold">
          RTR proof
        </h1>
        <p>Signed {moment.format(new Date(r.signed_at))}</p>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
          {facts.map(
            ([label, value]) =>
              value && (
                <div key={label} className="contents">
                  <dt className="font-medium">{label}</dt>
                  <dd>
                    <bdi>{value}</bdi>
                  </dd>
                </div>
              ),
          )}
        </dl>
        <section aria-labelledby="rtr-text">
          <h2 id="rtr-text" className="mb-1 font-semibold">
            The RTR text
          </h2>
          {r.rtr_text ? (
            <p className="whitespace-pre-wrap rounded-xl border border-line p-3">{r.rtr_text}</p>
          ) : (
            <p className="text-muted">No RTR text was saved with this RTR.</p>
          )}
        </section>
        <p className="text-small text-muted">
          Logged in CareerOS on {moment.format(new Date(r.created_at))}. This copy cannot be changed
          in CareerOS: only notes and a withdrawal can be added later.
        </p>
        <div className="flex flex-wrap items-center gap-3 print:hidden">
          <a
            href={getGetRtrProofUrl(r.id)}
            download
            className="inline-flex min-h-11 items-center font-medium text-primary underline"
          >
            Download proof file (.txt)
          </a>
          <SecondaryButton onClick={() => window.print()}>Print or save as PDF</SecondaryButton>
        </div>
      </article>
    </main>
  );
}
