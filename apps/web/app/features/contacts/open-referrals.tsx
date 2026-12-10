import { useListReferrals } from "@careeros/api-client";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";
import { REFERRAL_STATUS_LABELS, askedFor, dayText } from "./referral-words";

/** Network → Contacts: referral asks still waiting for an answer or a thank-you. */
export function OpenReferrals() {
  const referrals = useListReferrals({ open: true });
  let body;
  if (referrals.isPending) body = <p className="text-muted">Loading referral asks…</p>;
  else if (referrals.isError) {
    body = (
      <LoadError
        what="Referral asks"
        error={referrals.error}
        onRetry={() => void referrals.refetch()}
      />
    );
  } else if (referrals.data.items.length === 0) {
    body = <p className="text-muted">No open referral asks.</p>;
  } else {
    body = (
      <ul className="flex flex-col gap-2">
        {referrals.data.items.map((r) => (
          <li key={r.id} className="flex flex-wrap gap-x-2">
            <Link
              to={`/network/contacts/${r.contact.id}`}
              dir="auto"
              className="font-medium text-primary underline"
            >
              {r.contact.name}
            </Link>
            <bdi>{`${askedFor(r)} · asked ${dayText(r.asked_on)} · ${REFERRAL_STATUS_LABELS[r.status]}`}</bdi>
            {r.thank_you_on && !r.thanked_at && (
              <span className="text-small text-muted">Thank-you due {dayText(r.thank_you_on)}</span>
            )}
          </li>
        ))}
      </ul>
    );
  }
  return (
    <section aria-label="Open referral asks" className="flex flex-col gap-2">
      <h2 className="text-h2 font-semibold">Referrals</h2>
      {body}
    </section>
  );
}
