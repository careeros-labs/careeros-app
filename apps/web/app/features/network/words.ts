import type { RtrOut, VendorOut } from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

export const RTR_MEANING =
  "RTR = Right to represent: the vendor's permission to submit you for a job. Log each one before you sign, so two vendors never submit you for the same job.";

// Record<...> makes the compiler fail when the API adds a value we have no words for.
export const STATUS_LABELS: Record<RtrOut["status"], string> = {
  active: "Active",
  expired: "Expired",
  withdrawn: "Withdrawn",
};
export const TAX_LABELS: Record<NonNullable<RtrOut["tax_term"]>, string> = {
  c2c: "C2C",
  w2: "W2",
  "1099": "1099",
};
export const KIND_LABELS: Record<NonNullable<VendorOut["kind"]>, string> = {
  prime_vendor: "Prime vendor",
  staffing_agency: "Staffing agency",
  implementation_partner: "Implementation partner",
  consulting_firm: "Consulting firm",
};

// Dates are shown in UTC, so the day picked in a form is the day shown later.
const day = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
export const dateText = (iso: string) => day.format(new Date(iso));

const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  trailingZeroDisplay: "stripIfInteger",
});
/** "$70/hr" or "$70–$80/hr"; display only, the API keeps the decimals. */
export function rateText(low: string, high: string = low): string {
  const [a, b] = [money.format(Number(low)), money.format(Number(high))];
  return a === b ? `${a}/hr` : `${a}–${b}/hr`;
}

/** After any change: every RTR list and vendor (their scorecards count RTRs) loads again. */
export function useReloadNetwork() {
  const queryClient = useQueryClient();
  return () =>
    queryClient.invalidateQueries({
      predicate: ({ queryKey: [url] }) =>
        typeof url === "string" &&
        (url.startsWith("/api/v1/rtr") || url.startsWith("/api/v1/network/")),
    });
}
