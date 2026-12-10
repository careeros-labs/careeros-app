import {
  ApiError,
  type OfferOut,
  useAcceptOffer,
  useUndoAcceptOffer,
  useUpdateOffer,
} from "@careeros/api-client";
import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { TAX_TYPE_LABELS, payText, useReloadMoney } from "./words";
import { CounterDraft } from "./counter-draft";
import { AfterAccept } from "./after-accept";
import { GoQuiet, type QuietState } from "./go-quiet";

const pill = "rounded-full bg-soft px-2 text-small font-medium";

type Props = {
  offer: OfferOut;
  comparing: boolean;
  compareFull: boolean;
  onCompare: (on: boolean) => void;
};

function failure(error: unknown): string {
  if (error instanceof ApiError && error.code === "undo_window_passed") {
    return "The time to undo has passed.";
  }
  return "That did not work. Try again.";
}

/** One offer: who, what it pays, and Accept (with a 30-minute Undo) or Decline. */
export function OfferCard({ offer, comparing, compareFull, onCompare }: Props) {
  const id = useId();
  const reload = useReloadMoney();
  const name = offer.end_client ?? "Client unknown";
  // The server says whether this offer became a contract, so a reload keeps it.
  const contract = offer.contract ?? null;
  // The server empties undo_until once the 30 minutes pass; a late click gets a plain message.
  const canUndo = Boolean(contract?.undo_until);
  // A new key per Accept; a retry of the same Accept repeats the same key.
  const [key, setKey] = useState(() => crypto.randomUUID());
  // After Accept or Undo the pressed button goes away once the list reloads; focus then moves to the
  // button that replaced it (Undo after Accept, Accept after Undo).
  const [focusOn, setFocusOn] = useState<"undo" | "accept" | null>(null);
  // "Go quiet?" is a one-time offer right after an Accept in this visit, never on later visits.
  const [justAccepted, setJustAccepted] = useState(false);
  // Kept here, not in GoQuiet, so "Turn alerts back on" stays after an Undo of the Accept.
  const [quiet, setQuiet] = useState<QuietState | null>(null);
  const undoButton = useRef<HTMLButtonElement>(null);
  const acceptButton = useRef<HTMLButtonElement>(null);
  const accept = useAcceptOffer({
    request: { headers: { "Idempotency-Key": key } },
    mutation: {
      onSuccess: () => {
        setFocusOn("undo");
        setJustAccepted(true);
      },
      onSettled: reload,
    },
  });
  const undo = useUndoAcceptOffer({
    mutation: {
      onSuccess: () => {
        setKey(crypto.randomUUID());
        setFocusOn("accept");
      },
      onSettled: reload,
    },
  });
  const decline = useUpdateOffer({ mutation: { onSettled: reload } });
  useEffect(() => {
    let target: HTMLButtonElement | null = null;
    if (focusOn === "undo" && canUndo) target = undoButton.current;
    if (focusOn === "accept" && !contract) target = acceptButton.current;
    if (target) {
      target.focus();
      setFocusOn(null);
    }
  }, [focusOn, canUndo, contract]);
  const terms = [
    offer.vendor_chain.length ? offer.vendor_chain.join(" → ") : "No vendor written down",
    offer.net_days != null ? `paid net ${offer.net_days}` : null,
    offer.duration_months ? `${offer.duration_months} months` : null,
  ].filter(Boolean);
  const failed = accept.error ?? undo.error ?? decline.error;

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
          <output>Accepted. Contract made.</output>
          <Link
            to={`/money/contracts/${contract.id}`}
            className="font-medium text-primary underline"
          >
            Open the contract
          </Link>
          {canUndo && (
            <SecondaryButton
              ref={undoButton}
              busy={undo.isPending}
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
              ref={acceptButton}
              busy={accept.isPending}
              onClick={() => accept.mutate({ offerId: offer.id, data: {} })}
            >
              Accept
            </SecondaryButton>
            <SecondaryButton
              busy={decline.isPending}
              onClick={() => decline.mutate({ offerId: offer.id, data: { status: "declined" } })}
            >
              Decline
            </SecondaryButton>
          </div>
        )
      )}
      {offer.status === "open" && !contract && (
        <CounterDraft offerId={offer.id} offerRate={offer.rate_amount} />
      )}
      {justAccepted && contract && <AfterAccept offerId={offer.id} />}
      {((justAccepted && contract) || quiet) && <GoQuiet state={quiet} onChange={setQuiet} />}
      {failed && (
        <p role="alert" className="text-small text-danger">
          {failure(failed)}
        </p>
      )}
    </article>
  );
}
