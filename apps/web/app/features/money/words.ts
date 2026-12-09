import type { OfferComparedFlagsItem, OfferOut } from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

// Record<...> makes the compiler fail when the API adds a value we have no words for.
export const TAX_TYPE_LABELS: Record<OfferOut["tax_term"], string> = {
  c2c: "C2C",
  "1099": "1099",
  w2: "W2",
  salary: "Salary",
};
export const FLAG_LABELS: Record<OfferComparedFlagsItem, string> = {
  pay_when_paid: "Pay when paid",
  net_60_or_more: "Paid 60+ days after invoice",
  three_or_more_layers: "3+ vendor layers",
  client_unknown: "Client unknown",
  below_rate_floor: "Below your rate floor",
};

const cents = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  trailingZeroDisplay: "stripIfInteger",
});
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});
/** "$85/hr" or "$130,000/yr"; display only, the API keeps the decimals. */
export function payText(amount: string, period: "hour" | "year"): string {
  return period === "year"
    ? `${dollars.format(Number(amount))}/yr`
    : `${cents.format(Number(amount))}/hr`;
}
export const dollarText = (amount: string) => dollars.format(Number(amount));
export const moneyText = (amount: string) => cents.format(Number(amount));

/** After any change: every offer, contract, invoice and timesheet list loads again. */
export function useReloadMoney() {
  const queryClient = useQueryClient();
  return () =>
    queryClient.invalidateQueries({
      predicate: ({ queryKey: [url] }) =>
        typeof url === "string" &&
        ["/api/v1/offers", "/api/v1/contracts", "/api/v1/invoices", "/api/v1/timesheets"].some(
          (prefix) => url.startsWith(prefix),
        ),
    });
}
