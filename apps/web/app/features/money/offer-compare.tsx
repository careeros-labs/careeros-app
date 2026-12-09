import { useCompareOffers } from "@careeros/api-client";
import { useId } from "react";

import { FLAG_LABELS, dollarText } from "./words";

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
  return (
    <div className="flex flex-col gap-2 overflow-x-auto">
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
            <th scope="col">Watch out</th>
          </tr>
        </thead>
        <tbody>
          {result.data.items.map(({ offer, values, contract_value, flags }) => {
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
                <td>{flags.length ? flags.map((f) => FLAG_LABELS[f]).join(", ") : "None"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="text-small text-muted">{result.data.note}</p>
    </div>
  );
}
