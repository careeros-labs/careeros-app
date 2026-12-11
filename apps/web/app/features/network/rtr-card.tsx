import { type RtrOut, useUpdateRtr } from "@careeros/api-client";
import { useId } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { focusOnOpen, useAskFirst } from "../../lib/focus-later";
import { STATUS_LABELS, TAX_LABELS, dateText, rateText, useReloadNetwork } from "./words";

const pill = "rounded-full bg-soft px-2 text-small font-medium";

function WithdrawButton({ rtr, headingId }: { rtr: RtrOut; headingId: string }) {
  const ask = useAskFirst();
  const reload = useReloadNetwork();
  // A withdrawn RTR has no buttons left, so the focus goes to its heading.
  const withdraw = useUpdateRtr({
    mutation: {
      onSuccess: () => document.getElementById(headingId)?.focus(),
      onSettled: reload,
    },
  });
  return (
    <div className="flex flex-wrap items-center gap-2 pt-1">
      {ask.asking ? (
        <>
          <p className="text-small">
            Withdraw this RTR? <bdi>{rtr.vendor}</bdi> may no longer submit you for it.
          </p>
          <SecondaryButton
            busy={withdraw.isPending}
            onClick={() => withdraw.mutate({ rtrId: rtr.id, data: { status: "withdrawn" } })}
            onKeyDown={ask.keepOnEscape}
          >
            Yes, withdraw
          </SecondaryButton>
          <SecondaryButton ref={focusOnOpen} onClick={ask.keep} onKeyDown={ask.keepOnEscape}>
            Keep it
          </SecondaryButton>
        </>
      ) : (
        <SecondaryButton ref={ask.askRef} onClick={ask.ask}>
          Withdraw
        </SecondaryButton>
      )}
      {withdraw.isError && (
        <p role="alert" className="text-small text-danger">
          Could not withdraw the RTR. Try again.
        </p>
      )}
    </div>
  );
}

/** One RTR: who may submit you, for what, at what rate, and until when. */
export function RtrCard({ rtr }: { rtr: RtrOut }) {
  const id = useId();
  const chain = [rtr.vendor, rtr.prime_vendor && `prime ${rtr.prime_vendor}`, rtr.end_client]
    .filter(Boolean)
    .join(" → ");
  const rate = rtr.rate_per_hour
    ? `${rateText(rtr.rate_per_hour)}${rtr.tax_term ? ` ${TAX_LABELS[rtr.tax_term]}` : ""}`
    : "Rate not written down";
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={id} tabIndex={-1} className="font-semibold">
          <bdi>{rtr.title}</bdi>
        </h3>
        <span className={pill}>{STATUS_LABELS[rtr.status]}</span>
        {rtr.blanket && <span className={pill}>Blanket: any job at this client</span>}
      </div>
      <p>
        <bdi>{chain}</bdi>
      </p>
      {rtr.client_unknown && (
        <p className="text-small text-warn">
          End client not named: this vendor could send your resume anywhere.
        </p>
      )}
      <p className="text-small text-muted">
        {rate} · Signed {dateText(rtr.signed_at)} · Ends {dateText(rtr.expires_on)}
      </p>
      {rtr.override_reason && (
        <p className="text-small">
          Logged while another vendor held it, because: <bdi>{rtr.override_reason}</bdi>
        </p>
      )}
      {rtr.notes && <p className="text-small whitespace-pre-wrap">{rtr.notes}</p>}
      {rtr.rtr_text && (
        <details className="text-small">
          <summary className="cursor-pointer font-medium text-primary">RTR text</summary>
          <p className="mt-1 whitespace-pre-wrap">{rtr.rtr_text}</p>
        </details>
      )}
      <Link
        to={`/network/rtr/${rtr.id}/proof`}
        aria-label={`Proof: ${rtr.title}`}
        className="inline-flex min-h-11 items-center self-start text-small font-medium text-primary underline"
      >
        Proof
      </Link>
      {rtr.status === "active" && <WithdrawButton rtr={rtr} headingId={id} />}
    </article>
  );
}
