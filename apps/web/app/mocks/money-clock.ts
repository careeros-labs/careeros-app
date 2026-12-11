import type { MoneyClockIn, MoneyClockOut } from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// The money clock for the mock API and the tests: kept in memory, worked out like the API.
export function moneyClockApi(start: Partial<MoneyClockOut> = {}) {
  let state: MoneyClockOut = {
    mode: "range",
    range: null,
    savings: null,
    monthly_spend: null,
    runway_months: null,
    deadline_offer: false,
    deadline_reason: null,
    note: "Your estimate, only for you. It is not sent to AI and not shared with anyone.",
    ...start,
  };
  return {
    handlers: [
      http.get("/api/v1/me/money-clock", () => HttpResponse.json(state)),
      http.put("/api/v1/me/money-clock", async ({ request }) => {
        const body = (await request.json()) as MoneyClockIn;
        const months =
          body.mode === "exact" && body.savings != null && body.monthly_spend
            ? Math.round((body.savings / body.monthly_spend) * 10) / 10
            : null;
        const longest =
          months ?? { lt1: 1, "1to3": 3, "3to6": 6, "6plus": 99 }[body.range ?? "6plus"];
        state = {
          ...state,
          mode: body.mode,
          range: body.mode === "range" ? (body.range ?? null) : null,
          savings: body.mode === "exact" ? (body.savings ?? null) : null,
          monthly_spend: body.mode === "exact" ? (body.monthly_spend ?? null) : null,
          runway_months: months,
          deadline_offer: body.mode !== "off" && longest * 30.4 < 102,
          deadline_reason: body.mode !== "off" && longest * 30.4 < 102 ? "money" : null,
        };
        return HttpResponse.json(state);
      }),
    ],
  };
}
