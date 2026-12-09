import type {
  ContractOut,
  OfferCompareOut,
  OfferIn,
  OfferOut,
  OfferPatch,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Fictional offers and contracts for the mock API and the tests. Values here are only for the
// screens; the API does the real money maths.
export function makeContract(overrides: Partial<ContractOut> = {}): ContractOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000d1",
    offer_id: null,
    application_id: null,
    client: "Example Bank",
    vendor_chain: ["Arjun Staffing"],
    rate_history: [
      {
        amount: "85.00",
        currency: "USD",
        period: "hour",
        tax_term: "c2c",
        from_date: "2027-01-31",
      },
    ],
    start_date: "2027-01-31",
    end_date: "2027-07-31",
    status: "active",
    net_days: 30,
    created_at: "2027-01-20T12:00:00Z",
    undo_until: null,
    end_reason: null,
    extensions: [],
    ...overrides,
  };
}

export function makeOffer(overrides: Partial<OfferOut> = {}): OfferOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000c1",
    application_id: null,
    rtr_id: null,
    vendor_chain: ["Arjun Staffing"],
    layers: 1,
    end_client: "Example Bank",
    client_unknown: false,
    rate_amount: "85.00",
    rate_currency: "USD",
    rate_period: "hour",
    tax_term: "c2c",
    net_days: 30,
    pay_when_paid: false,
    start_date: "2027-01-31",
    duration_months: 6,
    reply_by: null,
    status: "open",
    notes: null,
    created_at: "2027-01-10T12:00:00Z",
    ...overrides,
  };
}

function contractFrom(offer: OfferOut): ContractOut {
  return {
    id: crypto.randomUUID(),
    offer_id: offer.id,
    application_id: offer.application_id,
    client: offer.end_client,
    vendor_chain: offer.vendor_chain,
    rate_history: [
      {
        amount: offer.rate_amount,
        currency: "USD",
        period: offer.rate_period,
        tax_term: offer.tax_term,
        from_date: offer.start_date,
      },
    ],
    start_date: offer.start_date,
    end_date: null,
    status: "active",
    net_days: offer.net_days,
    created_at: new Date().toISOString(),
    undo_until: new Date(Date.now() + 30 * 60_000).toISOString(),
    end_reason: null,
    extensions: [],
  };
}

const json = (body: unknown, status = 200) => HttpResponse.json(body as object, { status });
const error = (status: number, code: string, details: object = {}) =>
  json({ error: { code, message: code, details, request_id: "req_test" } }, status);

/** An in-memory money API: offers, compare, accept and undo, contracts. */
export function moneyApi(start: OfferOut[] = []) {
  const offers = [...start];
  const contracts: ContractOut[] = [];
  const accepted: { offerId: string; key: string | null }[] = [];
  const undone: string[] = [];
  const handlers = [
    http.get("/api/v1/offers", () => {
      // Like the API: each offer carries the contract it became, read from the contracts.
      const items = [...offers].reverse().map((offer) => {
        const contract = contracts.find((c) => c.offer_id === offer.id);
        return {
          ...offer,
          contract: contract ? { id: contract.id, undo_until: contract.undo_until } : null,
        };
      });
      return json({ items, next_cursor: null });
    }),
    http.post("/api/v1/offers", async ({ request }) => {
      const body = (await request.json()) as OfferIn;
      const offer = makeOffer({
        ...body,
        id: crypto.randomUUID(),
        vendor_chain: body.vendor_chain ?? [],
        layers: body.vendor_chain?.length ?? 0,
        end_client: body.end_client ?? null,
        client_unknown: !body.end_client,
        rate_amount: Number(body.rate_amount).toFixed(2),
        rate_period: body.tax_term === "salary" ? "year" : "hour",
        net_days: body.net_days ?? null,
        start_date: body.start_date ?? null,
        duration_months: body.duration_months ?? null,
        reply_by: body.reply_by ?? null,
        notes: body.notes ?? null,
        pay_when_paid: body.pay_when_paid ?? false,
        created_at: new Date().toISOString(),
      });
      offers.push(offer);
      return json(offer, 201);
    }),
    http.patch("/api/v1/offers/:id", async ({ request, params }) => {
      const at = offers.findIndex((o) => o.id === params.id);
      const current = offers[at];
      if (!current) return error(404, "not_found");
      offers[at] = { ...current, ...((await request.json()) as OfferPatch) } as OfferOut;
      return json(offers[at]);
    }),
    http.get("/api/v1/offers/compare", ({ request }) => {
      const ids = new URL(request.url).searchParams.getAll("ids");
      if (ids.length > 4) return error(422, "validation_failed");
      const picked = ids.map((id) => offers.find((o) => o.id === id));
      if (picked.some((o) => !o)) return error(404, "not_found");
      // shortcut: a fixed 1,744 hours a year; the API does the real maths.
      const items = (picked as OfferOut[]).map((offer) => {
        const yearly = (bench: number) =>
          offer.rate_period === "year"
            ? Number(offer.rate_amount)
            : Math.round(Number(offer.rate_amount) * (1904 - bench * 40));
        const flags = [
          ...(offer.pay_when_paid ? ["pay_when_paid"] : []),
          ...((offer.net_days ?? 0) >= 60 ? ["net_60_or_more"] : []),
          ...(offer.layers >= 3 ? ["three_or_more_layers"] : []),
          ...(offer.client_unknown && offer.tax_term !== "salary" ? ["client_unknown"] : []),
          ...(offer.tax_term === "c2c" && Number(offer.rate_amount) < 90
            ? ["below_rate_floor"]
            : []),
        ];
        return {
          offer,
          values: [0, 4, 8].map((b) => ({ bench_weeks: b, yearly_value: String(yearly(b)) })),
          contract_value: offer.duration_months
            ? String(Math.round((yearly(4) * offer.duration_months) / 12))
            : null,
          flags,
        };
      });
      return json({ items, note: "An estimate, not tax advice." } as OfferCompareOut);
    }),
    http.post("/api/v1/offers/:id/accept", ({ request, params }) => {
      const offer = offers.find((o) => o.id === params.id);
      if (!offer) return error(404, "not_found");
      accepted.push({ offerId: offer.id, key: request.headers.get("Idempotency-Key") });
      const earlier = contracts.find((c) => c.offer_id === offer.id);
      if (earlier) return json(earlier, 200);
      const contract = contractFrom(offer);
      contracts.push(contract);
      return json(contract, 201);
    }),
    http.post("/api/v1/offers/:id/accept/undo", ({ params }) => {
      const at = contracts.findIndex((c) => c.offer_id === params.id);
      if (at < 0) return error(404, "not_found");
      undone.push(String(params.id));
      contracts.splice(at, 1);
      return new HttpResponse(null, { status: 204 });
    }),
    http.get("/api/v1/contracts", () =>
      json({ items: [...contracts].reverse(), next_cursor: null }),
    ),
    http.get("/api/v1/contracts/:id", ({ params }) => {
      const contract = contracts.find((c) => c.id === params.id);
      return contract ? json(contract) : error(404, "not_found");
    }),
  ];
  return { handlers, offers, contracts, accepted, undone };
}
