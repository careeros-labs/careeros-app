import type { RtrScopeOut } from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// A fictional open-ended RTR's scope check and a vendor still to confirm.
export const SCOPE_WAITING: RtrScopeOut = {
  check: {
    warnings: [
      { code: "req", text: "It has no job or req number, so it is not tied to one job." },
      { code: "time", text: "It has no end date or time limit, so it could hold you for months." },
    ],
    suggested_wording:
      "I give Apex Staffing the right to represent me only for Example Bank, req [please fill: req ID], at $70.00/hr C2C, valid 45 days from the date I sign.",
  },
  confirmation_draft:
    "Hello,\n\nThank you for representing me. Please confirm you submitted me to Example Bank for req [please fill: req ID] at $70.00/hr C2C, and tell me the date you submitted me. I signed the RTR on 2027-03-01.\n\nThank you.",
  confirmed_at: null,
  mail_message_id: null,
  vendor_confirmed: 0,
  vendor_rtrs: 2,
};

/** One RTR's scope and confirmation, kept in memory; `calls` records what the screen sent. */
export function rtrScopeApi(state: RtrScopeOut = SCOPE_WAITING) {
  const calls = { reads: 0, confirms: [] as unknown[], undos: 0 };
  let now = state;
  const handlers = [
    http.get("/api/v1/rtr/:id/scope", () => {
      calls.reads += 1;
      return HttpResponse.json(now);
    }),
    http.put("/api/v1/rtr/:id/confirmation", async ({ request }) => {
      calls.confirms.push(await request.json());
      now = { ...now, confirmed_at: new Date().toISOString(), vendor_confirmed: 1 };
      return HttpResponse.json(now);
    }),
    http.delete("/api/v1/rtr/:id/confirmation", () => {
      calls.undos += 1;
      now = { ...now, confirmed_at: null, vendor_confirmed: 0 };
      return HttpResponse.json(now);
    }),
  ];
  return { handlers, calls };
}
