import { type ContractOut, useGetWarmContacts } from "@careeros/api-client";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { OVER_STATUSES, dateText, todayUtc } from "./words";

const SHOW_FROM_DAYS = 42; // 6 weeks before the end

const daysUntil = (iso: string) =>
  Math.round((Date.parse(`${iso}T00:00:00Z`) - Date.parse(`${todayUtc()}T00:00:00Z`)) / 86400000);

const whenText = (days: number) =>
  days >= 14 ? `${Math.floor(days / 7)} weeks` : days === 1 ? "1 day" : `${days} days`;

function ContactList({ contractId }: { contractId: string }) {
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);
  const warm = useGetWarmContacts(contractId);
  if (warm.isPending) return <div aria-hidden="true" className="h-16 rounded-card bg-soft" />;
  if (warm.isError) {
    return (
      <LoadError what="People to contact" error={warm.error} onRetry={() => void warm.refetch()} />
    );
  }
  const { items, note, ends_in_days: days } = warm.data;
  if (note === null || days === null) return null;
  return (
    <section
      aria-label="Line up your next contract"
      className="flex flex-col gap-2 rounded-2xl bg-soft p-3"
    >
      <p className="font-medium">
        Line up your next contract: ends {days === 0 ? "today" : `in ${whenText(days)}`}.{" "}
        {items.length > 0 ? "People to contact:" : "No past vendors or clients written down yet."}
      </p>
      {items.length > 0 && (
        <ul className="list-disc pl-5 text-small">
          {items.map((p) => (
            <li key={p.firm}>
              {/* The end client: a vendor agreement may forbid going around the vendor. */}
              {p.caution === "non_solicitation" && (
                <span className="font-medium text-warn">Careful: </span>
              )}
              <bdi className="font-medium">{p.firm}</bdi>
              {p.name && (
                <>
                  {" "}
                  (<bdi>{p.name}</bdi>)
                </>
              )}
              : <bdi>{p.why}</bdi>
              {p.last_contact && ` · last contact ${dateText(p.last_contact)}`}
            </li>
          ))}
        </ul>
      )}
      <div>
        <SecondaryButton
          onClick={() =>
            navigator.clipboard.writeText(note).then(
              () => setCopied("yes"),
              () => setCopied("no"),
            )
          }
        >
          Copy a short note
        </SecondaryButton>
      </div>
      <output className="text-small">
        {copied === "yes" && "Copied. Send it yourself to each person; CareerOS sends nothing."}
        {copied === "no" && (
          <>
            Could not copy. Select the note and copy it yourself:{" "}
            <span dir="auto" className="whitespace-pre-line">
              {note}
            </span>
          </>
        )}
      </output>
    </section>
  );
}

/** 4 to 6 weeks before a contract ends: who helped before, and a short note to copy. From 6 weeks
 * before the end it is open; earlier, one click shows it. Nothing is ever sent. */
export function WarmContacts({ contract }: { contract: ContractOut }) {
  const [asked, setAsked] = useState(false);
  const days = contract.end_date ? daysUntil(contract.end_date) : null;
  if (days === null || days < 0 || OVER_STATUSES.includes(contract.status)) return null;
  if (days > SHOW_FROM_DAYS && !asked) {
    return (
      <button
        type="button"
        onClick={() => setAsked(true)}
        className="self-start text-small text-primary underline"
      >
        Show contacts
      </button>
    );
  }
  return <ContactList contractId={contract.id} />;
}
