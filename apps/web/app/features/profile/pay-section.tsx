import { type ReactNode, useState } from "react";
import { useLocation } from "react-router";

import { RateLens } from "../money/rate-lens";
import { RulesBanner } from "../money/rules-banner";
import { RunwaySection, useRunwayLine } from "../money/runway";
import { SubmitCard } from "../money/submit-card";

/** A folded block: closed until opened, and its content is only loaded once it is open. */
function Fold({ id, summary, children }: { id: string; summary: string; children: ReactNode }) {
  const [open, setOpen] = useState(useLocation().hash === `#${id}`);
  return (
    <details
      id={id}
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      className="rounded-card border border-line bg-surface p-4"
    >
      <summary className="min-h-11 cursor-pointer font-semibold">{summary}</summary>
      {open && <div className="mt-3">{children}</div>}
    </details>
  );
}

function Runway() {
  const { id, status } = useRunwayLine();
  if (status === "loading") return <p className="text-muted">Loading…</p>;
  if (id === "") {
    return (
      <p>
        Nothing to show. This appears when a contract you are on ends within 8 weeks. Only you see
        it.
      </p>
    );
  }
  return <RunwaySection contractId={id} />;
}

/** Pay on Me: your floors against the market, plus two private tools kept folded away. */
export function PaySection() {
  return (
    <section aria-labelledby="pay-heading" className="mt-10 flex flex-col gap-4">
      <h2 id="pay-heading" className="text-h2 font-semibold">
        Pay
      </h2>
      <p className="text-muted">
        Your pay floors are saved above, in what you are looking for. Offers and contracts are in
        the application they belong to.
      </p>
      {/* Rule lists about work status, permits or pay that are old or undated. */}
      <RulesBanner />
      <RateLens />
      <Fold id="runway" summary="Contract runway (private)">
        <Runway />
      </Fold>
      <Fold id="submit-card" summary="Submit card for vendors">
        <SubmitCard />
      </Fold>
    </section>
  );
}
