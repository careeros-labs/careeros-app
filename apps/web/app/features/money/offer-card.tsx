import {
  type ContractOut,
  type OfferOut,
  useAcceptOffer,
  useUndoAcceptOffer,
  useUpdateOffer,
} from "@careeros/api-client";
import { useId, useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { TAX_TYPE_LABELS, payText, useReloadMoney } from "./words";

const pill = "rounded-full bg-soft px-2 text-small font-medium";

type Props = {
  offer: OfferOut;
  comparing: boolean;
  compareFull: boolean;
  onCompare: (on: boolean) => void;
};

/** One offer: who, what it pays, and Accept (with a 30-minute Undo) or Decline. */
export function OfferCard({ offer, comparing, compareFull, onCompare }: Props) {
  const id = useId();
  const reload = useReloadMoney();
  const name = offer.end_client ?? "Client unknown";
  const [contract, setContract] = useState<ContractOut | null>(null);
  // A new key per Accept click; a retry of the same click repeats the same key.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const accept = useAcceptOffer({
    request: { headers: { "Idempotency-Key": key } },
    mutation: { onSuccess: setContract, onSettled: reload },
  });
  const undo = useUndoAcceptOffer({
    mutation: {
      onSuccess: () => {
        setContract(null);
        setKey(crypto.randomUUID());
      },
      onSettled: reload,
    },
  });
  const decline = useUpdateOffer({ mutation: { onSettled: reload } });
  const terms = [
    offer.vendor_chain.length ? offer.vendor_chain.join(" → ") : "No vendor written down",
    offer.net_days != null ? `paid net ${offer.net_days}` : null,
    offer.duration_months ? `${offer.duration_months} months` : null,
  ].filter(Boolean);

  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-2 rounded-2xl border border-line p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={id} className="font-semibold">
          <bdi>{name}</bdi>
        </h3>
        <span className={pill}>
          {payText(offer.rate_amount, offer.rate_period)} {TAX_TYPE_LABELS[offer.tax_term]}
        </span>
        {offer.status === "declined" && <span className={pill}>Declined</span>}
        <label className="ml-auto inline-flex items-center gap-2 text-small">
          <input
            type="checkbox"
            checked={comparing}
            disabled={!comparing && compareFull}
            onChange={(e) => onCompare(e.target.checked)}
            aria-label={`Compare ${name}`}
            className="size-4"
          />
          Compare
        </label>
      </div>
      <p className="text-small text-muted">
        <bdi>{terms.join(" · ")}</bdi>
      </p>
      {contract ? (
        <div className="flex flex-wrap items-center gap-2">
          <p>Accepted. Contract made.</p>
          <Link
            to={`/money/contracts/${contract.id}`}
            className="font-medium text-primary underline"
          >
            Open the contract
          </Link>
          {contract.undo_until && (
            <SecondaryButton
              disabled={undo.isPending}
              onClick={() => undo.mutate({ offerId: offer.id })}
            >
              Undo
            </SecondaryButton>
          )}
        </div>
      ) : (
        offer.status === "open" && (
          <div className="flex flex-wrap gap-2">
            <SecondaryButton
              disabled={accept.isPending}
              onClick={() => accept.mutate({ offerId: offer.id, data: {} })}
            >
              Accept
            </SecondaryButton>
            <SecondaryButton
              disabled={decline.isPending}
              onClick={() => decline.mutate({ offerId: offer.id, data: { status: "declined" } })}
            >
              Decline
            </SecondaryButton>
          </div>
        )
      )}
      {(accept.isError || undo.isError || decline.isError) && (
        <p role="alert" className="text-small text-danger">
          That did not work. Try again.
        </p>
      )}
    </article>
  );
}
