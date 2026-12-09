import type { WorkAuthorizationOut } from "@careeros/api-client";

import {
  CITIZENSHIP_LABELS,
  CLEARANCE_LABELS,
  EXPORT_CONTROL_LABELS,
  GREEN_CARD_RIGHTS_URL,
  SPONSORSHIP_LABELS,
} from "../../lib/job-labels";
import { SafeLink } from "../../lib/safe-link";
import { FactItem } from "./job-facts";

/** Who may be hired, in the posting's own words. Never guessed: a missing fact says "Not stated". */
// A value newer than this screen shows as it came, so a stated fact never turns into "Not stated".
export function WorkAuthorization({ facts }: { facts: WorkAuthorizationOut }) {
  const { citizenship, sponsorship, clearance, export_control: exportControl } = facts;
  return (
    <section aria-labelledby="work-authorization" className="rounded-card border border-line p-4">
      <h3 id="work-authorization" className="font-semibold">
        Work authorization
      </h3>
      <dl>
        <FactItem
          label="Citizenship"
          value={citizenship.value && (CITIZENSHIP_LABELS[citizenship.value] ?? citizenship.value)}
          quote={citizenship.quote}
        />
        <FactItem
          label="Sponsorship"
          value={sponsorship.value && (SPONSORSHIP_LABELS[sponsorship.value] ?? sponsorship.value)}
          quote={sponsorship.quote}
        />
        <FactItem
          label="Clearance"
          value={clearance.value && (CLEARANCE_LABELS[clearance.value] ?? clearance.value)}
          quote={clearance.quote}
        />
        <FactItem
          label="Export control"
          value={
            exportControl.value &&
            (EXPORT_CONTROL_LABELS[exportControl.value] ?? exportControl.value)
          }
          quote={exportControl.quote}
        />
      </dl>
      {citizenship.value === "usc" && clearance.value == null && (
        <p role="note" className="pt-2 text-small">
          US citizens only, and the post asks for no security clearance. US law protects many green
          card holders, refugees and asylees from being turned away for not being citizens, unless a
          law, regulation, executive order or government contract requires it. Treat this as a
          warning sign.{" "}
          <SafeLink href={GREEN_CARD_RIGHTS_URL}>Your rights (US Justice Department)</SafeLink>
        </p>
      )}
      <p className="pt-2 text-small text-muted">
        <span className="font-medium">Not legal advice.</span> {facts.note}
      </p>
    </section>
  );
}
