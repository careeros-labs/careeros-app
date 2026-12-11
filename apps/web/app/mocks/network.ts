import type {
  RateConvertIn,
  RateConvertOut,
  RtrCheckIn,
  RtrCheckOut,
  RtrIn,
  RtrOut,
  RtrPatch,
  VendorIn,
  VendorOut,
  VendorPatch,
  VendorTrust,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Fictional RTRs, vendors and a rate conversion for the mock API and the tests.
export function makeRtr(overrides: Partial<RtrOut> = {}): RtrOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000a1",
    vendor: "Arjun Staffing",
    prime_vendor: null,
    end_client: "Example Bank",
    client_unknown: false,
    title: "Senior Data Engineer",
    job_id: null,
    mail_message_id: null,
    rate_per_hour: "70.00",
    tax_term: "c2c",
    signed_at: "2027-03-01T12:00:00Z",
    expires_on: "2027-05-30",
    rtr_text: null,
    blanket: false,
    notes: null,
    status: "active",
    override_reason: null,
    created_at: "2027-03-01T12:00:00Z",
    ...overrides,
  };
}

export function makeVendor(overrides: Partial<VendorOut> = {}): VendorOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000b1",
    name: "Arjun Staffing",
    kind: "staffing_agency",
    notes: null,
    avoid: false,
    avoid_reason: null,
    created_at: "2027-03-01T12:00:00Z",
    scorecard: scorecard([]),
    ...overrides,
  };
}

export const UNKNOWN_TRUST: VendorTrust = {
  level: "unknown",
  summary: "Trust: unknown — domain age unknown",
  reasons: [{ code: "domain_age_unknown", sign: "fact", text: "domain age unknown" }],
  domain: null,
  registered_on: null,
};

export const RISKY: VendorTrust = {
  level: "risky",
  summary: "Trust: risky — domain 3 weeks old; 2 scam-shield warnings",
  reasons: [
    { code: "young_domain", sign: "warning", text: "domain 3 weeks old" },
    { code: "scam_signs", sign: "warning", text: "2 scam-shield warnings" },
  ],
  domain: "meeratech.example",
  registered_on: "2027-02-08",
};

export const RATE_CONVERSION: RateConvertOut = {
  from_tax_type: "c2c",
  amount: "70",
  cases: [0, 4, 8].map((bench) => ({
    bench_weeks: bench,
    paid_hours: String(1928 - bench * 40),
    yearly_value: String(118000 - bench * 6000),
    equivalents: [
      { tax_type: "1099", amount: "70.00", period: "hour", currency: "USD", note: null },
      {
        tax_type: "w2",
        amount: String(59 - bench / 2),
        period: "hour",
        currency: "USD",
        note: null,
      },
      {
        tax_type: "salary",
        amount: String(118000 - bench * 6000),
        period: "year",
        currency: "USD",
      },
    ],
  })),
  assumptions: [
    {
      name: "hours_per_week",
      value: "40",
      editable: true,
      label: "guess",
      source_url: null,
      checked_on: null,
    },
    {
      name: "holidays",
      value: "8",
      editable: true,
      label: "fact",
      source_url: "https://www.bls.gov/opub/ted/2018/holidays.htm",
      checked_on: "2026-12-09",
    },
    {
      name: "ss_wage_base",
      value: "184500",
      editable: false,
      label: "fact",
      source_url: "https://www.ssa.gov/news/en/cola/factsheets/2026.html",
      checked_on: "2026-12-09",
    },
  ],
  note: "An estimate, not tax advice. It leaves out income tax; ask your accountant.",
};

const key = (name: string | null | undefined) =>
  (name ?? "")
    .toLowerCase()
    .replace(/[,.]|\b(inc|llc)\b/g, "")
    .trim();
const json = (body: unknown, status = 200) => HttpResponse.json(body as object, { status });
const error = (status: number, code: string, details: object = {}) =>
  json({ error: { code, message: "", details } }, status);

function scorecard(rtrs: RtrOut[]): VendorOut["scorecard"] {
  const rates = rtrs.flatMap((r) => (r.rate_per_hour ? [Number(r.rate_per_hour)] : []));
  const signed = rtrs.map((r) => r.signed_at).sort();
  return {
    rtrs: rtrs.length,
    active_rtrs: rtrs.filter((r) => r.status === "active").length,
    first_rtr_at: signed[0] ?? null,
    last_rtr_at: signed.at(-1) ?? null,
    end_clients: [...new Set(rtrs.flatMap((r) => (r.end_client ? [r.end_client] : [])))],
    min_rate_per_hour: rates.length ? Math.min(...rates).toFixed(2) : null,
    max_rate_per_hour: rates.length ? Math.max(...rates).toFixed(2) : null,
    submissions: 0,
    replies: 0,
    reply_rate: {
      numerator: 0,
      denominator: 0,
      rate: null,
      wilson_low: null,
      wilson_high: null,
      enough_data: false,
      maturity: "still_open",
      text: "0 of 0",
    },
  };
}

/**
 * RTR, vendor and rate endpoints that keep everything in memory and follow the API's rules: the same
 * job is a block, the same end client and title a warning; an Idempotency-Key with another body is 422.
 */
export function networkApi() {
  const rtrs: RtrOut[] = [];
  const vendors: VendorOut[] = [];
  const created: { body: RtrIn; key: string | null }[] = [];
  const checked: RtrCheckIn[] = [];
  const patched: RtrPatch[] = [];
  const trust = new Map<string, VendorTrust>(); // by vendor name key; unknown when not set
  const trustOf = (name: string) => trust.get(key(name)) ?? UNKNOWN_TRUST;
  const keys = new Map<string, { body: string; rtr: RtrOut }>();
  // shortcut: no applications here, so the reply counts are the ones stored on the vendor.
  const withCard = (v: VendorOut) => {
    const { submissions, replies, reply_rate } = v.scorecard;
    const card = scorecard(rtrs.filter((r) => key(r.vendor) === key(v.name)));
    return { ...v, scorecard: { ...card, submissions, replies, reply_rate } };
  };

  // shortcut: "similar title" is the same title here; the API compares words.
  function holders(want: RtrCheckIn) {
    return rtrs
      .filter((r) => r.status === "active" && key(r.vendor) !== key(want.vendor))
      .flatMap((r) => {
        if (want.job_id && r.job_id === want.job_id) return [{ r, block: true }];
        const sameClient = want.end_client && key(r.end_client) === key(want.end_client);
        return sameClient && key(r.title) === key(want.title) ? [{ r, block: false }] : [];
      })
      .sort((a, b) => Number(b.block) - Number(a.block));
  }

  function addVendor(body: VendorIn) {
    const same = vendors.find((v) => key(v.name) === key(body.name));
    if (same) return { vendor: same, status: 200 };
    const vendor = makeVendor({ ...body, id: crypto.randomUUID(), kind: body.kind ?? null });
    vendors.push(vendor);
    return { vendor, status: 201 };
  }

  const handlers = [
    http.get("/api/v1/rtr", ({ request }) => {
      const q = new URL(request.url).searchParams;
      const has = (value: string | null, wanted: string | null) =>
        !wanted || key(value).includes(key(wanted));
      const found = rtrs
        .filter((r) => !q.get("status") || r.status === q.get("status"))
        .filter((r) => has(r.vendor, q.get("vendor")) && has(r.end_client, q.get("end_client")))
        .sort((a, b) => b.signed_at.localeCompare(a.signed_at));
      const start = Number(q.get("cursor") ?? 0);
      const end = start + Number(q.get("limit") ?? 25);
      return json({
        items: found.slice(start, end),
        next_cursor: end < found.length ? String(end) : null,
      });
    }),
    http.post("/api/v1/rtr/check", async ({ request }) => {
      const want = (await request.json()) as RtrCheckIn;
      checked.push(want);
      const found = holders(want);
      const avoided = vendors.find((v) => key(v.name) === key(want.vendor) && v.avoid);
      return json({
        conflicts: found.map((h) => h.r),
        blocked: found.some((h) => h.block),
        client_unknown: !want.end_client,
        vendor_avoided: Boolean(avoided),
        avoid_reason: avoided?.avoid_reason ?? null,
        vendor_trust: trustOf(want.vendor),
        same_job_hints: [],
      } satisfies RtrCheckOut);
    }),
    http.post("/api/v1/rtr", async ({ request }) => {
      const body = (await request.json()) as RtrIn;
      const idempotencyKey = request.headers.get("Idempotency-Key");
      created.push({ body, key: idempotencyKey });
      if (!idempotencyKey) return error(400, "idempotency_key_required");
      const earlier = keys.get(idempotencyKey);
      if (earlier && earlier.body !== JSON.stringify(body))
        return error(422, "idempotency_key_reused");
      if (earlier) return json(earlier.rtr, 201);
      const [first] = holders(body);
      if (first && (first.block || !body.override_reason)) {
        const { id, vendor, end_client, signed_at } = first.r;
        const details = { rtr_id: id, vendor, end_client, signed_at, can_override: !first.block };
        return error(409, "rtr_conflict", details);
      }
      const now = new Date().toISOString();
      const signed = body.signed_at ?? now;
      const rtr = makeRtr({
        ...body,
        id: crypto.randomUUID(),
        end_client: body.end_client ?? null,
        client_unknown: !body.end_client,
        prime_vendor: body.prime_vendor ?? null,
        job_id: body.job_id ?? null,
        mail_message_id: body.mail_message_id ?? null,
        rate_per_hour: body.rate_per_hour == null ? null : Number(body.rate_per_hour).toFixed(2),
        tax_term: body.tax_term ?? null,
        signed_at: signed,
        expires_on:
          body.expires_on ?? new Date(Date.parse(signed) + 90 * 864e5).toISOString().slice(0, 10),
        blanket: body.blanket ?? false,
        created_at: now,
      });
      rtrs.push(rtr);
      keys.set(idempotencyKey, { body: JSON.stringify(body), rtr });
      addVendor({ name: body.vendor });
      return json(rtr, 201);
    }),
    http.patch("/api/v1/rtr/:id", async ({ request, params }) => {
      const at = rtrs.findIndex((r) => r.id === params.id);
      const current = rtrs[at];
      if (!current) return error(404, "not_found");
      const patch = (await request.json()) as RtrPatch;
      patched.push(patch);
      rtrs[at] = {
        ...current,
        ...(patch.status ? { status: patch.status } : {}),
        notes: patch.notes ?? current.notes,
      };
      return json(rtrs[at]);
    }),
    http.get("/api/v1/network/vendors", ({ request }) => {
      const avoid = new URL(request.url).searchParams.get("avoid");
      const items = vendors
        .filter((v) => avoid === null || String(v.avoid) === avoid)
        .map(withCard);
      return json({ items });
    }),
    http.post("/api/v1/network/vendors", async ({ request }) => {
      const { vendor, status } = addVendor((await request.json()) as VendorIn);
      return json(withCard(vendor), status);
    }),
    http.get("/api/v1/network/vendors/:id", ({ params }) => {
      const vendor = vendors.find((v) => v.id === params.id);
      if (!vendor) return error(404, "not_found");
      return json({
        ...withCard(vendor),
        rtrs: rtrs.filter((r) => key(r.vendor) === key(vendor.name)),
      });
    }),
    http.get("/api/v1/network/vendors/:id/trust", ({ params }) => {
      const vendor = vendors.find((v) => v.id === params.id);
      return vendor ? json(trustOf(vendor.name)) : error(404, "not_found");
    }),
    http.patch("/api/v1/network/vendors/:id", async ({ request, params }) => {
      const at = vendors.findIndex((v) => v.id === params.id);
      const current = vendors[at];
      if (!current) return error(404, "not_found");
      // The screens never send null for avoid, so the patch fits a vendor as it is.
      vendors[at] = { ...current, ...((await request.json()) as Partial<VendorOut> & VendorPatch) };
      return json(withCard(vendors[at]));
    }),
    // shortcut: scales the fixed example instead of doing the maths; the API does the real thing.
    http.post("/api/v1/rates/convert", async ({ request }) => {
      const body = (await request.json()) as RateConvertIn;
      if (Number(body.assumptions?.hours_per_week ?? 40) < 8) {
        const loc = ["body", "assumptions", "hours_per_week"];
        const msg = "Hours a year after days off and 8 bench weeks must be at least 200.";
        return error(422, "validation_failed", { fields: [{ loc, msg }] });
      }
      const scale = Number(body.amount) / (body.from_tax_type === "salary" ? 118000 : 70);
      return json({
        ...RATE_CONVERSION,
        from_tax_type: body.from_tax_type,
        amount: String(body.amount),
        cases: RATE_CONVERSION.cases.map((c) => ({
          ...c,
          yearly_value: (Number(c.yearly_value) * scale).toFixed(0),
          equivalents: c.equivalents
            .filter((e) => e.tax_type !== body.from_tax_type)
            .map((e) => ({ ...e, amount: e.amount && (Number(e.amount) * scale).toFixed(2) })),
        })),
      } satisfies RateConvertOut);
    }),
  ];
  return { handlers, rtrs, vendors, created, checked, patched, trust };
}
