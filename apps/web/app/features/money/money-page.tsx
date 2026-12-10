import { useSearchParams } from "react-router";

import { Chip } from "../../components/chip";
import { ComparePay } from "../../lib/compare-pay";
import { WaitOrTake } from "../../lib/wait-or-take";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { ContractsTab } from "./contracts-tab";
import { InvoicesTab } from "./invoices-tab";
import { OffersTab } from "./offers-tab";
import { SubmitCard } from "./submit-card";

const money = placeById("money");

/** Money: offers, contracts, invoices and the submit card, one tab each, the tab in the URL. */
export function MoneyPage() {
  const [url, setUrl] = useSearchParams();
  const tab = url.get("tab") ?? "offers";
  return (
    <>
      <PageHeader title={money.label} purpose={money.purpose} />
      <div className="mb-4 flex flex-wrap items-center gap-4">
        <fieldset className="flex gap-1.5">
          <legend className="sr-only">Show</legend>
          <Chip kind="choice" selected={tab === "offers"} onClick={() => setUrl({})}>
            Offers
          </Chip>
          <Chip
            kind="choice"
            selected={tab === "contracts"}
            onClick={() => setUrl({ tab: "contracts" })}
          >
            Contracts
          </Chip>
          <Chip
            kind="choice"
            selected={tab === "invoices"}
            onClick={() => setUrl({ tab: "invoices" })}
          >
            Invoices
          </Chip>
          <Chip kind="choice" selected={tab === "card"} onClick={() => setUrl({ tab: "card" })}>
            Submit card
          </Chip>
        </fieldset>
        <div className="ml-auto flex flex-wrap gap-2">
          <ComparePay />
          <WaitOrTake />
        </div>
      </div>
      {tab === "contracts" ? (
        <ContractsTab />
      ) : tab === "invoices" ? (
        <InvoicesTab />
      ) : tab === "card" ? (
        <SubmitCard />
      ) : (
        <OffersTab />
      )}
    </>
  );
}
