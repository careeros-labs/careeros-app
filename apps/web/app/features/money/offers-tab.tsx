import { useListOffers } from "@careeros/api-client";
import { useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { MONEY_PAGE_LIMIT } from "../applications/money-tabs";
import { OfferCard } from "./offer-card";
import { OfferCompare } from "./offer-compare";
import { OfferForm } from "./offer-form";

const MAX_COMPARE = 4;

/** Offers you are weighing: add them, compare up to 4, accept one into a contract. */
export function OffersTab({ applicationId }: { applicationId?: string }) {
  const [adding, setAdding] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const [shown, setShown] = useState<string[] | null>(null);
  // shortcut: the first page (100 newest offers); add "Show more" when people keep more offers.
  const offers = useListOffers({ limit: MONEY_PAGE_LIMIT });
  // With an application, only its offers (the list API has no filter, so the page is cut here).
  const items = (offers.data?.items ?? []).filter(
    (o) => !applicationId || o.application_id === applicationId,
  );

  function choose(id: string, on: boolean) {
    setChosen((old) => (on ? [...old, id].slice(0, MAX_COMPARE) : old.filter((x) => x !== id)));
  }

  let list;
  if (offers.isPending) {
    list = (
      <div aria-busy="true" className="h-40 rounded-card bg-soft">
        <span className="sr-only">Loading offers</span>
      </div>
    );
  } else if (isForbidden(offers.error)) list = <NoAccess />;
  else if (offers.isError) {
    list = (
      <div role="alert" className="flex flex-col items-start gap-2 py-6">
        <p>Offers could not be loaded.</p>
        <SecondaryButton onClick={() => void offers.refetch()}>Try again</SecondaryButton>
      </div>
    );
  } else if (items.length === 0) {
    list = <p className="py-6">No offers yet. Add one to compare it and keep track of it.</p>;
  } else {
    list = (
      <div className="flex flex-col gap-3">
        {items.map((offer) => (
          <OfferCard
            key={offer.id}
            offer={offer}
            comparing={chosen.includes(offer.id)}
            compareFull={chosen.length >= MAX_COMPARE}
            onCompare={(on) => choose(offer.id, on)}
          />
        ))}
      </div>
    );
  }

  return (
    <section aria-labelledby="offers-heading" className="flex flex-col gap-4">
      <h2 id="offers-heading" className="sr-only">
        Offers
      </h2>
      <div className="flex flex-wrap items-center gap-3">
        {!adding && <PrimaryButton onClick={() => setAdding(true)}>Add an offer</PrimaryButton>}
        {chosen.length > 0 && (
          <SecondaryButton onClick={() => setShown(chosen)}>
            Compare {chosen.length} {chosen.length === 1 ? "offer" : "offers"}
          </SecondaryButton>
        )}
      </div>
      {adding && <OfferForm applicationId={applicationId} onDone={() => setAdding(false)} />}
      {shown && <OfferCompare ids={shown} />}
      {list}
    </section>
  );
}
