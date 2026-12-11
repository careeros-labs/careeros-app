import { type OfferOut, useCompareOffers } from "@careeros/api-client";
import { useId } from "react";

import { monthsUntil } from "../../lib/runway";
import { type OfferText, WaitOrTake } from "../../lib/wait-or-take";
import { FLAG_LABELS, dollarText, todayUtc } from "./words";
import { ScrollBox } from "../../components/scroll-box";

/** The offer as the calculator's input; null when its pay period does not fit its pay type. */
function asChoice(offer: OfferOut): OfferText | null {
  if ((offer.tax_term === "salary") !== (offer.rate_period === "year")) return null;
  const start = monthsUntil(offer.start_date, todayUtc());
  return { amount: offer.rate_amount, from: offer.tax_term, start: String(start) };
}

/** Up to 4 offers side by side: yearly value for 0/4/8 unpaid bench weeks, contract value, flags. */
export function OfferCompare({ ids }: { ids: string[] }) {
  const captionId = useId();
  const result = useCompareOffers({ ids });
  if (result.isPending) return <output>Comparing…</output>;
  if (result.isError) {
    return (
      <p role="alert" className="text-danger">
        The offers could not be compared. Try again.
      </p>
    );
  }
  const choices = result.data.items.map(({ offer }) => asChoice(offer));
  const [first, second] = choices;
  const pair =
    choices.length === 2 && first && second
      ? ([first, second] satisfies [OfferText, OfferText])
      : null;
  return (
    <ScrollBox label="Offers side by side" className="flex flex-col gap-2">
      <table aria-labelledby={captionId} className="w-full text-left">
        <caption id={captionId} className="text-left font-semibold">
          Offers side by side
        </caption>
        <thead>
          <tr>
            <th scope="col">Offer</th>
            <th scope="col">Value a year (4 bench weeks)</th>
            <th scope="col">Range (0–8 bench weeks)</th>
            <th scope="col">Whole contract</th>
            <th scope="col">Cash before first pay</th>
            <th scope="col">Watch out</th>
          </tr>
        </thead>
        <tbody>
          {result.data.items.map(({ offer, values, contract_value, flags, cash_gap }) => {
            const [none, four, eight] = values;
            return (
              <tr key={offer.id}>
                <th scope="row">
                  <bdi>{offer.end_client ?? "Client unknown"}</bdi>
                </th>
                <td>{four ? dollarText(four.yearly_value) : "–"}</td>
                <td>
                  {none && eight
                    ? `${dollarText(eight.yearly_value)} – ${dollarText(none.yearly_value)}`
                    : "–"}
                </td>
                <td>{contract_value ? dollarText(contract_value) : "No length given"}</td>
                <td>{cash_gap ? dollarText(cash_gap) : "–"}</td>
                <td>{flags.length ? flags.map((f) => FLAG_LABELS[f]).join(", ") : "None"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="text-small text-muted">
        {result.data.note} Cash before first pay is the money you carry while the first invoice is
        not paid yet (about 20 days plus the net days of pay); it is not financial advice.
      </p>
      {pair && (
        <div>
          <WaitOrTake buttonText="Take these 2 now or wait?" initial={pair} />
        </div>
      )}
    </ScrollBox>
  );
}
