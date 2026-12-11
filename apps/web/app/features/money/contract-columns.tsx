import { type ContractOut, useListContracts } from "@careeros/api-client";

import { OVER_STATUSES, TAX_TYPE_LABELS, dateText, payText, todayUtc } from "./words";

const DAY_MS = 86_400_000;

/** The contracts of these applications, by application id; nothing is asked while off. */
export function useApplicationContracts(applicationIds: string[], on: boolean) {
  // shortcut: the first 100 rows on screen; ask in batches if people load more than 100.
  const ids = applicationIds.slice(0, 100);
  const contracts = useListContracts(
    { application_id: ids, limit: 100 },
    { query: { enabled: on && ids.length > 0 } },
  );
  const byApplication = new Map<string, ContractOut>();
  // Newest first: when one application has two contracts, the newest one is shown.
  for (const c of contracts.data?.items ?? []) {
    if (c.application_id && !byApplication.has(c.application_id)) {
      byApplication.set(c.application_id, c);
    }
  }
  return byApplication;
}

/** "12 days", "1 day", "Ends today", or "Over" once the end has passed or the contract ended. */
export function daysLeftText(contract: ContractOut, today = todayUtc()): string | null {
  if (OVER_STATUSES.includes(contract.status)) return "Over";
  if (!contract.end_date) return null;
  const days = Math.round((Date.parse(contract.end_date) - Date.parse(today)) / DAY_MS);
  if (days < 0) return "Over";
  if (days === 0) return "Ends today";
  return days === 1 ? "1 day" : `${days} days`;
}

export function ContractHeaders() {
  return (
    <>
      <th className="px-3 py-2 font-medium">Rate</th>
      <th className="px-3 py-2 font-medium">Client</th>
      <th className="px-3 py-2 font-medium">Ends</th>
      <th className="px-3 py-2 font-medium">Days left</th>
    </>
  );
}

export function ContractCells({ contract }: { contract: ContractOut | undefined }) {
  const rate = contract?.rate_history.at(-1);
  return (
    <>
      <td className="px-3 py-2 text-small">
        {rate && `${payText(rate.amount, rate.period)} ${TAX_TYPE_LABELS[rate.tax_term]}`}
      </td>
      <td className="px-3 py-2 text-small">
        <bdi>{contract?.client}</bdi>
      </td>
      <td className="px-3 py-2 text-small">{contract?.end_date && dateText(contract.end_date)}</td>
      <td className="px-3 py-2 text-small">{contract && daysLeftText(contract)}</td>
    </>
  );
}
