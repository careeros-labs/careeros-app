import { useListContracts } from "@careeros/api-client";

import { ComparePay } from "../../lib/compare-pay";
import { WaitOrTake } from "../../lib/wait-or-take";
import { ContractDetail } from "../money/contract-page";
import { OffersTab } from "../money/offers-tab";

// Stages where an offer exists or has been answered. Rejected, withdrawn and no-reply
// applications never had one, so they get no Offer tab.
const OFFER_STAGES = ["offer", "negotiating", "accepted"];
export const hasOfferTab = (stage: string) => OFFER_STAGES.includes(stage);

// The API's largest page.
export const MONEY_PAGE_LIMIT = 100;

/** This application's contracts: the Contract tab shows only when there is one. */
export function useApplicationContracts(applicationId: string) {
  // shortcut: the first page (100 newest contracts) is searched; page it when people keep more.
  const contracts = useListContracts({ limit: MONEY_PAGE_LIMIT });
  return (contracts.data?.items ?? []).filter((c) => c.application_id === applicationId);
}

/** Offer tab: this application's offers, with counter draft, pay compare and wait-or-take. */
export function OfferPanel({ applicationId }: { applicationId?: string }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-2">
        <ComparePay />
        <WaitOrTake />
      </div>
      <OffersTab applicationId={applicationId} />
    </div>
  );
}

/** Contract tab: each contract of this application with its timesheets and invoices. */
export function ContractPanel({ contractIds }: { contractIds: string[] }) {
  return (
    <div className="flex flex-col gap-8">
      {contractIds.map((id) => (
        <ContractDetail key={id} contractId={id} />
      ))}
    </div>
  );
}
