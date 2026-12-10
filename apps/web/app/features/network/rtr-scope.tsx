import {
  type RtrOut,
  useConfirmRtrSubmission,
  useGetRtrScope,
  useUnconfirmRtrSubmission,
} from "@careeros/api-client";
import { useId, useRef, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { dateText, useReloadNetwork } from "./words";

/** Text the person may edit, then copy. CareerOS never sends it. */
function CopyBox({ label, text }: { label: string; text: string }) {
  const id = useId();
  const box = useRef<HTMLTextAreaElement>(null);
  const [copied, setCopied] = useState<"yes" | "failed" | null>(null);
  const copy = () =>
    navigator.clipboard.writeText(box.current?.value ?? "").then(
      () => setCopied("yes"),
      () => setCopied("failed"),
    );
  return (
    <div className="flex flex-col items-start gap-1">
      <label htmlFor={id} className="font-medium">
        {label}
      </label>
      <textarea
        id={id}
        key={text}
        ref={box}
        defaultValue={text}
        rows={4}
        className="w-full rounded-xl border border-line-strong bg-surface px-3 py-2 font-sans"
      />
      <SecondaryButton onClick={copy}>Copy</SecondaryButton>
      {copied && (
        <output className="text-small">
          {copied === "yes"
            ? "Copied."
            : "Copy did not work: select the text and copy it yourself."}
        </output>
      )}
    </div>
  );
}

function ScopeBody({ rtr }: { rtr: RtrOut }) {
  const scope = useGetRtrScope(rtr.id);
  const reload = useReloadNetwork();
  // Other cards of this vendor show its count too, so every RTR query loads again.
  const confirm = useConfirmRtrSubmission({ mutation: { onSettled: reload } });
  const undo = useUnconfirmRtrSubmission({ mutation: { onSettled: reload } });
  if (scope.isPending) return <p className="text-small text-muted">Loading…</p>;
  if (scope.isError) {
    return (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p className="text-small">The scope check could not be loaded.</p>
        <SecondaryButton onClick={() => void scope.refetch()}>Try again</SecondaryButton>
      </div>
    );
  }
  const { check, confirmation_draft, confirmed_at, vendor_confirmed, vendor_rtrs } = scope.data;
  let checked;
  if (!check) {
    checked = (
      <p>No RTR text saved, so its wording was not checked. Paste it when you log an RTR.</p>
    );
  } else if (check.warnings.length === 0) {
    checked = <p>The wording names one client, a req number, a rate and an end date.</p>;
  } else {
    checked = (
      <>
        <p>This RTR is open-ended. For your next RTR with this vendor, ask for narrower wording:</p>
        <ul className="list-disc pl-5">
          {check.warnings.map((w) => (
            <li key={w.code}>{w.text}</li>
          ))}
        </ul>
        {check.suggested_wording && (
          <CopyBox
            label="Narrower wording (fill each “[please fill: …]”)"
            text={check.suggested_wording}
          />
        )}
      </>
    );
  }
  const failed = confirm.isError || undo.isError;
  return (
    <div className="flex flex-col gap-3">
      {checked}
      <CopyBox
        label="Ask the vendor to confirm (check it; CareerOS never sends it)"
        text={confirmation_draft}
      />
      <div className="flex flex-wrap items-center gap-2">
        {confirmed_at ? (
          <>
            <p>Vendor confirmed on {dateText(confirmed_at)}.</p>
            <SecondaryButton busy={undo.isPending} onClick={() => undo.mutate({ rtrId: rtr.id })}>
              Back to waiting
            </SecondaryButton>
          </>
        ) : (
          <>
            <p>Waiting for the vendor to confirm.</p>
            <SecondaryButton
              busy={confirm.isPending}
              onClick={() => confirm.mutate({ rtrId: rtr.id, data: {} })}
            >
              Vendor confirmed
            </SecondaryButton>
          </>
        )}
      </div>
      <p className="text-small text-muted">
        <bdi>{rtr.vendor}</bdi>: {vendor_confirmed} of {vendor_rtrs} active RTRs confirmed
      </p>
      {failed && (
        <p role="alert" className="text-small">
          Could not save that. Try again.
        </p>
      )}
    </div>
  );
}

/** Is the RTR open-ended, and did the vendor confirm it submitted you? Loads only when opened. */
export function RtrScope({ rtr }: { rtr: RtrOut }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="flex flex-col items-start gap-2 text-small">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="cursor-pointer font-medium text-primary"
      >
        Scope and vendor confirmation
      </button>
      {open && (
        <div id={id} className="w-full rounded-card bg-soft p-3">
          <ScopeBody rtr={rtr} />
        </div>
      )}
    </div>
  );
}
