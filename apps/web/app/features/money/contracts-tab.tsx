import { type ContractOut, useListContracts, useListReminders } from "@careeros/api-client";
import { useId } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { WarmContacts } from "./warm-contacts";
import { CONTRACT_STATUS_LABELS, dateText, endText, payText } from "./words";

const pill = "rounded-full bg-soft px-2 text-small font-medium";

function ContractCard({ contract }: { contract: ContractOut }) {
  const id = useId();
  const name = contract.client ?? "Client unknown";
  const rate = contract.rate_history.at(-1);
  const dates = [
    contract.start_date && `Started ${dateText(contract.start_date)}`,
    endText(contract),
  ].filter(Boolean);
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={id} className="font-semibold">
          <bdi>{name}</bdi>
        </h3>
        <span className={pill}>{CONTRACT_STATUS_LABELS[contract.status]}</span>
        {rate && <span className={pill}>{payText(rate.amount, rate.period)}</span>}
      </div>
      <p className="text-small text-muted">{dates.join(" · ") || "No dates written down"}</p>
      <Link
        to={`/money/contracts/${contract.id}`}
        aria-label={`Open ${name}`}
        className="self-start font-medium text-primary underline"
      >
        Open
      </Link>
      <WarmContacts contract={contract} />
    </article>
  );
}

/** Contracts: what is coming up (end dates), then every contract. */
export function ContractsTab() {
  // shortcut: the first page (25 newest contracts); add "Show more" when people keep more.
  const contracts = useListContracts();
  const reminders = useListReminders();
  let list;
  if (contracts.isPending) {
    list = (
      <div aria-busy="true" className="h-40 rounded-card bg-soft">
        <span className="sr-only">Loading contracts</span>
      </div>
    );
  } else if (isForbidden(contracts.error)) list = <NoAccess />;
  else if (contracts.isError) {
    list = (
      <div role="alert" className="flex flex-col items-start gap-2 py-6">
        <p>Contracts could not be loaded.</p>
        <SecondaryButton onClick={() => void contracts.refetch()}>Try again</SecondaryButton>
      </div>
    );
  } else if (contracts.data.items.length === 0) {
    list = <p className="py-6">No contracts yet. Accept an offer to make one.</p>;
  } else {
    list = (
      <div className="flex flex-col gap-3">
        {contracts.data.items.map((c) => (
          <ContractCard key={c.id} contract={c} />
        ))}
      </div>
    );
  }
  const coming = reminders.data?.items ?? [];
  return (
    <section aria-labelledby="contracts-heading" className="flex flex-col gap-4">
      <h2 id="contracts-heading" className="sr-only">
        Contracts
      </h2>
      {coming.length > 0 && (
        <section aria-labelledby="coming-heading" className="rounded-2xl bg-soft p-4">
          <h3 id="coming-heading" className="font-semibold">
            Coming up
          </h3>
          <ul className="list-disc pl-5">
            {coming.map((r) => (
              <li key={`${r.contract_id}-${r.days_before}`}>
                {dateText(r.due_on)}: <bdi>{r.message}</bdi>
              </li>
            ))}
          </ul>
        </section>
      )}
      {list}
    </section>
  );
}
