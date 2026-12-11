import { useListContracts, useListOffers } from "@careeros/api-client";
import { Link, useSearchParams } from "react-router";

import { ContractDetail } from "../money/contract-page";
import { OfferCard } from "../money/offer-card";
import { MONEY_PAGE_LIMIT } from "./money-tabs";

const link = "inline-flex min-h-11 items-center font-medium text-primary underline";

/** Offers and contracts whose application is gone or never set: the only way to reach them. */
export function UnlinkedMoney() {
  const [url] = useSearchParams();
  const offers = useListOffers({ limit: MONEY_PAGE_LIMIT });
  const contracts = useListContracts({ limit: MONEY_PAGE_LIMIT });
  const looseOffers = (offers.data?.items ?? []).filter((o) => !o.application_id);
  const looseContracts = (contracts.data?.items ?? []).filter((c) => !c.application_id);
  if (looseOffers.length + looseContracts.length === 0) return null;
  const openId = url.get("unlinked");
  const offer = looseOffers.find((o) => o.id === openId);
  const contract = looseContracts.find((c) => c.id === openId);
  return (
    <section aria-labelledby="unlinked-heading" className="mt-8 flex flex-col gap-3">
      <h2 id="unlinked-heading" className="text-lg font-semibold">
        Offers and contracts not linked to an application
      </h2>
      <ul className="flex flex-col">
        {looseOffers.map((o) => (
          <li key={o.id}>
            <Link to={`?unlinked=${o.id}`} className={link}>
              Offer: {o.end_client ?? "Client unknown"}
            </Link>
          </li>
        ))}
        {looseContracts.map((c) => (
          <li key={c.id}>
            <Link to={`?unlinked=${c.id}`} className={link}>
              Contract: {c.client ?? "Client unknown"}
            </Link>
          </li>
        ))}
      </ul>
      {offer && <OfferCard offer={offer} comparing={false} compareFull onCompare={() => {}} />}
      {contract && <ContractDetail contractId={contract.id} />}
    </section>
  );
}
