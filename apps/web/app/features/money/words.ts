import {
  ApiError,
  type ContractOut,
  type OfferComparedFlagsItem,
  type OfferOut,
  type TermOut,
} from "@careeros/api-client";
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
        [
          "/api/v1/offers",
          "/api/v1/contracts",
          "/api/v1/invoices",
          "/api/v1/timesheets",
          "/api/v1/insurance",
        ].some((prefix) => url.startsWith(prefix)),
    });
}

export const CONTRACT_STATUS_LABELS: Record<ContractOut["status"], string> = {
  active: "Active",
  extended: "Extended",
  ended: "Ended",
  cut_early: "Cut early",
  converted: "Converted to full time",
};
export const TERM_STATE_LABELS: Record<TermOut["state"], string> = {
  unchecked: "Not checked yet",
  in_contract: "In the contract",
  not_in_contract: "Not in the contract",
  ask: "Ask about it",
};

// Dates are shown in UTC, so the day picked in a form is the day shown later.
const day = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
export const dateText = (iso: string) => day.format(new Date(iso));

// The list reloads after a clash, so the screen already shows the latest when this is read.
export const CHANGED_ELSEWHERE =
  "This changed in another tab or device. The latest is shown now; check it and try again.";

/** "3" -> the If-Match header that says which version this screen loaded. */
export const ifMatch = (version: number) => ({ "If-Match": `"${version}"` });

/** The server's own reason for a refused field (a 422), a version clash (409), else the fallback. */
export function serverReason(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.code === "conflict") return CHANGED_ELSEWHERE;
  if (error instanceof ApiError && error.code === "validation_failed") {
    const fields = (error.details as { fields?: { msg?: string }[] } | undefined)?.fields;
    if (fields?.[0]?.msg) return fields[0].msg;
  }
  return fallback;
}

export const OVER_STATUSES: ContractOut["status"][] = ["ended", "cut_early", "converted"];

/** "Ends 31 Jul 2027", or "Planned end 31 Jul 2027" once the contract is over. */
export function endText(contract: ContractOut): string | null {
  if (!contract.end_date) return null;
  const word = OVER_STATUSES.includes(contract.status) ? "Planned end" : "Ends";
  return `${word} ${dateText(contract.end_date)}`;
}

/** Today as YYYY-MM-DD in UTC: the app counts days in UTC. */
export const todayUtc = () => new Date().toISOString().slice(0, 10);
