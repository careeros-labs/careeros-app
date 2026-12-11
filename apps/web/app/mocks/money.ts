import type {
  ContractInsuranceOut,
  ContractOut,
  InsurancePolicyIn,
  InsurancePolicyOut,
  InsuranceRequirementIn,
  InvoiceIn,
  InvoiceOut,
  InvoicePatch,
  ContractPatch,
  ExtensionIn,
  ReminderOut,
  TermsOut,
  TermsPatch,
  WarmContactOut,
  WarmContactsOut,
  TimesheetIn,
  TimesheetOut,
  TimesheetPatch,
  OfferCompareOut,
  OfferIn,
  OfferOut,
  OfferPatch,
  StartCheckOut,
  StartCheckStepOut,
  StartCheckSwitchIn,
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
    version: 1,
    ...overrides,
  };
}

const TERM_ITEMS = [
  "payment_terms",
  "pay_when_paid",
  "termination_notice",
  "non_compete",
  "non_solicit",
  "right_to_hire_fee",
  "insurance",
  "hours_cap",
  "renewal",
  "intellectual_property",
  "exclusivity",
] as const;

function termsOut(contractId: string, marks: Record<string, string>, version: number): TermsOut {
  const items = TERM_ITEMS.map((item) => ({
    item,
    label: item.replaceAll("_", " "),
    what_to_check: `What to look for: ${item.replaceAll("_", " ")}.`,
    state: (marks[item] ?? "unchecked") as TermsOut["items"][number]["state"],
  }));
  return {
    contract_id: contractId,
    items,
    checked: items.filter((i) => i.state !== "unchecked").length,
    to_ask: items.filter((i) => i.state === "ask").length,
    note: "A list to read your contract with, not legal advice.",
    version,
  };
}

/** Due date, status and days late from the dates, like the API (counted in whole UTC days). */
function settle(invoice: InvoiceOut): InvoiceOut {
  const day = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / 864e5;
  const due =
    invoice.sent_on && invoice.net_days != null
      ? new Date((day(invoice.sent_on) + invoice.net_days) * 864e5).toISOString().slice(0, 10)
      : null;
  const today = Math.floor(Date.now() / 864e5);
  let status: InvoiceOut["status"] = "open";
  if (invoice.paid_on) {
    status = Number(invoice.paid_amount) < Number(invoice.amount) ? "short_paid" : "paid";
  } else if (!invoice.sent_on) status = "draft";
  else if (due && day(due) < today) status = "overdue";
  const late = status === "overdue" && due ? today - day(due) : 0;
  return { ...invoice, due_on: due, status, days_late: late };
}

/** Status and days left from the expiry date, like the API (UTC days, 30 = expiring). */
function policyOut(policy: InsurancePolicyOut): InsurancePolicyOut {
  const left = Math.round(
    (Date.parse(`${policy.expires_on}T00:00:00Z`) -
      Date.parse(new Date().toISOString().slice(0, 10))) /
      864e5,
  );
  const status = left < 0 ? "expired" : left <= 30 ? "expiring" : "ok";
  return { ...policy, days_left: left, status };
}

function insuranceOut(
  contractId: string,
  needs: {
    id: string;
    contract_id: string;
    kind: InsurancePolicyOut["kind"];
    minimum_amount: string;
  }[],
  policies: InsurancePolicyOut[],
): ContractInsuranceOut {
  // shortcut: a simpler pick than the API's (highest cover only); the API decides for real.
  const requirements = needs
    .filter((n) => n.contract_id === contractId)
    .map((n) => {
      const best =
        policies
          .filter((p) => p.kind === n.kind)
          .sort((a, b) => Number(b.limit_amount) - Number(a.limit_amount))[0] ?? null;
      let status: ContractInsuranceOut["requirements"][number]["status"] = "ok";
      let message = "Covered.";
      if (!best) [status, message] = ["missing", "No policy of this kind on file."];
      else if (best.status === "expired") [status, message] = ["expired", "Your policy expired."];
      else if (Number(best.limit_amount) < Number(n.minimum_amount))
        [status, message] = ["too_low", "The contract asks more than your policy covers."];
      else if (best.status === "expiring")
        [status, message] = ["expiring", "Your policy ends soon."];
      return { ...n, status, message, policy: best ? policyOut(best) : null };
    });
  return { contract_id: contractId, requirements };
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
    version: 1,
  };
}

/** Like the API: an If-Match with another version is refused; no If-Match is taken as before. */
function stale(request: Request, version: number): boolean {
  const tag = request.headers.get("If-Match");
  return tag !== null && tag.replace(/^W\//, "").replaceAll('"', "") !== String(version);
}

const json = (body: unknown, status = 200) => HttpResponse.json(body as object, { status });
const error = (status: number, code: string, details: object = {}) =>
  json({ error: { code, message: code, details, request_id: "req_test" } }, status);

/** An in-memory money API: offers, compare, accept and undo, contracts. */
export function moneyApi(start: OfferOut[] = [], startContracts: ContractOut[] = []) {
  const offers = [...start];
  const contracts: ContractOut[] = [...startContracts];
  const terms = new Map<string, Record<string, string>>();
  const reminders: ReminderOut[] = [];
  const warmContacts: WarmContactOut[] = [
    {
      name: null,
      firm: "Arjun Staffing",
      why: "Your vendor on this contract at Example Bank",
      last_contact: "2027-01-20",
    },
    {
      name: null,
      firm: "Lakeside Talent",
      why: "RTR signed 3 Mar 2026 for Example Air",
      last_contact: "2026-03-03",
    },
    {
      name: null,
      firm: "Example Bank",
      why: "Your client on this contract. Check your vendor agreement's non-solicitation clause before contacting them directly.",
      last_contact: "2027-01-20",
      caution: "non_solicitation",
    },
  ];
  const timesheets: TimesheetOut[] = [];
  const startTicks = new Map<string, Partial<Record<StartCheckStepOut["key"], string>>>();
  const startSwitch = { on: true };
  const startSteps: [StartCheckStepOut["key"], string][] = [
    ["background_check", "Background check done"],
    ["work_order", "Work order or contract signed"],
    ["equipment", "Laptop and other equipment received"],
    ["start_confirmed", "Start date confirmed with the client"],
  ];
  // Like the API, without the 5 quiet days: a test that needs them answers with its own body.
  function startCheck(contract: ContractOut): StartCheckOut {
    const done = startTicks.get(contract.id) ?? {};
    const active =
      startSwitch.on &&
      (contract.status === "active" || contract.status === "extended") &&
      !timesheets.some((t) => t.contract_id === contract.id && t.approved_on);
    return {
      contract_id: contract.id,
      on: startSwitch.on,
      active,
      steps: active
        ? startSteps.map(([key, title]) => ({
            key,
            title,
            why: "A start date usually waits for it.",
            path: "/inbox",
            done_at: done[key] ?? null,
            quiet: false,
          }))
        : [],
      // Not this contract's own vendor or client: they are not a backup.
      vendors: active
        ? warmContacts
            .filter((w) => w.firm !== contract.client && !contract.vendor_chain.includes(w.firm))
            .slice(0, 3)
        : [],
    };
  }
  const invoices: InvoiceOut[] = [];
  const policies: InsurancePolicyOut[] = [];
  const needs: {
    id: string;
    contract_id: string;
    kind: InsurancePolicyOut["kind"];
    minimum_amount: string;
  }[] = [];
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
          cash_gap:
            offer.net_days != null && ["c2c", "1099"].includes(offer.tax_term)
              ? String(Math.round((Number(offer.rate_amount) * 1744 * (20 + offer.net_days)) / 365))
              : null,
        };
      });
      return json({ items, note: "An estimate, not tax advice." } as OfferCompareOut);
    }),
    http.get("/api/v1/rules/freshness", () => json({ files: [], banner: false, note: "" })),
    http.get("/api/v1/offers/:id/after-accept", () =>
      json({
        autopilot: {
          paused: false,
          suggested_until: null,
          pause_path: "/api/v1/autopilot/pause",
        },
        withdrawals: [],
      }),
    ),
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
    http.get("/api/v1/contracts", ({ request }) => {
      const only = new URL(request.url).searchParams.getAll("application_id");
      const items = [...contracts].reverse();
      return json({
        items: only.length ? items.filter((c) => only.includes(c.application_id ?? "")) : items,
        next_cursor: null,
      });
    }),
    http.get("/api/v1/contracts/:id", ({ params }) => {
      const contract = contracts.find((c) => c.id === params.id);
      return contract ? json(contract) : error(404, "not_found");
    }),
    http.patch("/api/v1/contracts/:id", async ({ request, params }) => {
      const at = contracts.findIndex((c) => c.id === params.id);
      const current = contracts[at];
      if (!current) return error(404, "not_found");
      if (stale(request, current.version)) return error(409, "conflict");
      const patch = (await request.json()) as ContractPatch;
      contracts[at] = {
        ...current,
        ...patch,
        status: patch.status ?? current.status,
        version: current.version + 1,
      };
      return json(contracts[at]);
    }),
    http.post("/api/v1/contracts/:id/extensions", async ({ request, params }) => {
      const at = contracts.findIndex((c) => c.id === params.id);
      const current = contracts[at];
      if (!current) return error(404, "not_found");
      if (stale(request, current.version)) return error(409, "conflict");
      const body = (await request.json()) as ExtensionIn;
      if (["ended", "cut_early", "converted"].includes(current.status))
        return error(422, "validation_failed");
      const last = current.rate_history.at(-1);
      contracts[at] = {
        ...current,
        end_date: body.end_date,
        status: "extended",
        version: current.version + 1,
        rate_history:
          body.rate_amount && last
            ? [
                ...current.rate_history,
                {
                  ...last,
                  amount: Number(body.rate_amount).toFixed(2),
                  from_date: body.from_date ?? null,
                },
              ]
            : current.rate_history,
        extensions: [
          ...(current.extensions ?? []),
          {
            id: crypto.randomUUID(),
            end_date: body.end_date,
            rate_amount: body.rate_amount ? Number(body.rate_amount).toFixed(2) : null,
            from_date: body.from_date ?? null,
            created_at: new Date().toISOString(),
          },
        ],
      };
      return json(contracts[at], 201);
    }),
    http.get("/api/v1/contracts/:id/terms", ({ params }) => {
      const id = String(params.id);
      const contract = contracts.find((c) => c.id === id);
      if (!contract) return error(404, "not_found");
      return json(termsOut(id, terms.get(id) ?? {}, contract.version));
    }),
    http.patch("/api/v1/contracts/:id/terms", async ({ request, params }) => {
      const id = String(params.id);
      const at = contracts.findIndex((c) => c.id === id);
      const contract = contracts[at];
      if (!contract) return error(404, "not_found");
      if (stale(request, contract.version)) return error(409, "conflict");
      const body = (await request.json()) as TermsPatch;
      terms.set(id, { ...terms.get(id), ...body.items });
      contracts[at] = { ...contract, version: contract.version + 1 };
      return json(termsOut(id, terms.get(id) ?? {}, contract.version + 1));
    }),
    http.get("/api/v1/reminders", () => json({ items: reminders })),
    http.get("/api/v1/contracts/:id/runway", ({ params }) => {
      const contract = contracts.find((c) => c.id === params.id);
      if (!contract) return error(404, "not_found");
      const end = contract.end_date;
      const base = { contract_id: contract.id, end_date: end, estimates: [] };
      if (!end) {
        return json({
          ...base,
          state: "no_end_date",
          weeks_left: null,
          days_left: null,
          this_week_steps: 0,
          steps: [],
          note: "Add the end date of this contract and the plan will appear. Nothing is guessed.",
        });
      }
      const days = Math.round(
        (Date.parse(end) - Date.parse(new Date().toISOString().slice(0, 10))) / 864e5,
      );
      const weeks = Math.ceil(days / 7);
      const step = (key: string, title: string, from: number, to: number) => ({
        key,
        title,
        why: `Why ${key}.`,
        path: "/jobs",
        from_weeks: from,
        to_weeks: to,
        when:
          weeks > from ? ("later" as const) : weeks < to ? ("earlier" as const) : ("now" as const),
      });
      // The same keys and windows as the API's rules.
      const steps = [
        step("extension", "Ask about an extension", 8, 6),
        step("tell_vendor", "Tell your vendor you are looking", 8, 6),
        step("update_resume", "Add this contract to your resume", 8, 6),
        step("saved_searches", "Set saved searches for your next role", 8, 6),
        step("warm_contacts", "Write to people who helped you before", 6, 4),
        step("apply_weekly", "Apply to a few matching jobs this week", 6, 4),
        step("interviews", "Keep interviews moving", 4, 2),
        step("rtr_care", "Check which vendor may submit you where", 4, 2),
        step("bridge_work", "Look at short bridge work", 1, 0),
      ];
      return json({
        ...base,
        state: "running",
        weeks_left: weeks,
        days_left: days,
        this_week_steps: steps.filter((x) => x.when === "now").length,
        steps,
        note: null,
      });
    }),
    http.get("/api/v1/contracts/:id/warm-contacts", ({ params }) => {
      const contract = contracts.find((c) => c.id === params.id);
      if (!contract) return error(404, "not_found");
      const end = contract.end_date;
      const days = end
        ? Math.round((Date.parse(end) - Date.parse(new Date().toISOString().slice(0, 10))) / 864e5)
        : null;
      const body: WarmContactsOut = {
        contract_id: contract.id,
        end_date: end,
        ends_in_days: days,
        in_window: days !== null && days >= 28 && days <= 42,
        items: warmContacts,
        note: `Hi, I hope you are doing well. My current contract ends on ${end}.\n\nRavi`,
      };
      return json(body);
    }),
    http.get("/api/v1/contracts/:id/start-check", ({ params }) => {
      const contract = contracts.find((c) => c.id === params.id);
      return contract ? json(startCheck(contract)) : error(404, "not_found");
    }),
    http.put("/api/v1/contracts/start-check", async ({ request }) => {
      startSwitch.on = ((await request.json()) as StartCheckSwitchIn).on;
      return json({ on: startSwitch.on });
    }),
    ...(["put", "delete"] as const).map((method) =>
      http[method]("/api/v1/contracts/:id/start-check/:step", ({ params }) => {
        const contract = contracts.find((c) => c.id === params.id);
        if (!contract) return error(404, "not_found");
        const done = startTicks.get(contract.id) ?? {};
        const step = params.step as StartCheckStepOut["key"];
        if (method === "put") done[step] ??= new Date().toISOString();
        else delete done[step];
        startTicks.set(contract.id, done);
        return json(startCheck(contract));
      }),
    ),
    http.get("/api/v1/timesheets", ({ request }) => {
      const contractId = new URL(request.url).searchParams.get("contract_id");
      if (!contracts.some((c) => c.id === contractId)) return error(404, "not_found");
      const items = timesheets
        .filter((t) => t.contract_id === contractId)
        .sort((a, b) => b.week_start.localeCompare(a.week_start));
      return json({ items });
    }),
    http.post("/api/v1/timesheets", async ({ request }) => {
      const body = (await request.json()) as TimesheetIn;
      if (new Date(`${body.week_start}T00:00:00Z`).getUTCDay() !== 1) {
        const fields = [{ loc: ["body", "week_start"], msg: "A week starts on a Monday." }];
        return error(422, "validation_failed", { fields });
      }
      if (
        timesheets.some(
          (t) => t.contract_id === body.contract_id && t.week_start === body.week_start,
        )
      )
        return error(409, "conflict");
      const sheet: TimesheetOut = {
        id: crypto.randomUUID(),
        contract_id: body.contract_id,
        week_start: body.week_start,
        hours: Number(body.hours).toFixed(2),
        submitted_on: body.submitted_on ?? null,
        approved_on: null,
        status: body.submitted_on ? "submitted" : "draft",
        working_days_waiting: 0,
        created_at: new Date().toISOString(),
        version: 1,
      };
      timesheets.push(sheet);
      return json(sheet, 201);
    }),
    http.patch("/api/v1/timesheets/:id", async ({ request, params }) => {
      const at = timesheets.findIndex((t) => t.id === params.id);
      const current = timesheets[at];
      if (!current) return error(404, "not_found");
      if (stale(request, current.version)) return error(409, "conflict");
      const next = {
        ...current,
        ...((await request.json()) as TimesheetPatch),
        version: current.version + 1,
      } as TimesheetOut;
      next.status = next.approved_on ? "approved" : next.submitted_on ? "submitted" : "draft";
      timesheets[at] = next;
      return json(next);
    }),
    http.delete("/api/v1/timesheets/:id", ({ request, params }) => {
      const at = timesheets.findIndex((t) => t.id === params.id);
      const current = timesheets[at];
      if (!current) return error(404, "not_found");
      if (stale(request, current.version)) return error(409, "conflict");
      timesheets.splice(at, 1);
      return new HttpResponse(null, { status: 204 });
    }),
    http.get("/api/v1/invoices", () => json({ items: [...invoices].reverse(), next_cursor: null })),
    http.post("/api/v1/invoices", async ({ request }) => {
      const body = (await request.json()) as InvoiceIn;
      const contract = contracts.find((c) => c.id === body.contract_id);
      if (!contract) return error(404, "not_found");
      if (invoices.some((i) => i.contract_id === body.contract_id && i.number === body.number))
        return error(409, "conflict");
      const invoice = settle({
        id: crypto.randomUUID(),
        contract_id: contract.id,
        client: contract.client,
        number: body.number,
        period_start: body.period_start,
        period_end: body.period_end,
        hours: body.hours == null ? null : Number(body.hours).toFixed(2),
        amount: Number(body.amount).toFixed(2),
        currency: "USD",
        sent_on: body.sent_on ?? null,
        net_days: body.net_days ?? contract.net_days,
        due_on: null,
        paid_on: null,
        paid_amount: null,
        status: "draft",
        days_late: 0,
        created_at: new Date().toISOString(),
      });
      invoices.push(invoice);
      return json(invoice, 201);
    }),
    http.patch("/api/v1/invoices/:id", async ({ request, params }) => {
      const at = invoices.findIndex((i) => i.id === params.id);
      const current = invoices[at];
      if (!current) return error(404, "not_found");
      const patch = (await request.json()) as InvoicePatch;
      const next = { ...current, ...patch } as InvoiceOut;
      if (patch.paid_on && patch.paid_amount === undefined) next.paid_amount = next.amount;
      if (patch.paid_on === null) next.paid_amount = null;
      invoices[at] = settle(next);
      return json(invoices[at]);
    }),
    http.get("/api/v1/invoices/summary", () => {
      const months = new Map<string, { invoiced: number; paid: number; owed: number }>();
      for (const i of invoices) {
        const m = months.get(i.period_end.slice(0, 7)) ?? { invoiced: 0, paid: 0, owed: 0 };
        m.invoiced += Number(i.amount);
        m.paid += Number(i.paid_amount ?? 0);
        if (i.sent_on && i.status !== "paid")
          m.owed += Number(i.amount) - Number(i.paid_amount ?? 0);
        months.set(i.period_end.slice(0, 7), m);
      }
      const list = [...months].sort(([a], [b]) => b.localeCompare(a));
      return json({
        months: list.map(([month, m]) => ({
          month,
          invoiced: m.invoiced.toFixed(2),
          paid: m.paid.toFixed(2),
          owed: m.owed.toFixed(2),
        })),
        currency: "USD",
      });
    }),
    http.get("/api/v1/invoices/:id/reminder-draft", ({ params }) => {
      const invoice = invoices.find((i) => i.id === params.id);
      if (!invoice) return error(404, "not_found");
      if (!["overdue", "short_paid"].includes(invoice.status))
        return error(422, "validation_failed");
      return json({
        subject: `Payment reminder: invoice ${invoice.number}`,
        body: `Hello,\n\nInvoice ${invoice.number} is now ${invoice.days_late} days past due.\n`,
        note: "A draft for you to copy. CareerOS never sends it.",
      });
    }),
    http.get("/api/v1/insurance/policies", () =>
      // Like the API: a list shows only the last 4 of a policy number.
      json({
        items: [...policies]
          .sort((x, y) => x.expires_on.localeCompare(y.expires_on))
          .map((p) => ({
            ...p,
            // Like the API: the last 4 only when the number has 8 or more characters.
            policy_number:
              p.policy_number &&
              (p.policy_number.length >= 8 ? `•••• ${p.policy_number.slice(-4)}` : "••••"),
          })),
      }),
    ),
    http.post("/api/v1/insurance/policies", async ({ request }) => {
      const body = (await request.json()) as InsurancePolicyIn;
      const policy = policyOut({
        id: crypto.randomUUID(),
        kind: body.kind,
        insurer: body.insurer,
        policy_number: body.policy_number ?? null,
        limit_amount: Number(body.limit_amount).toFixed(2),
        currency: "USD",
        expires_on: body.expires_on,
        status: "ok",
        days_left: 0,
        created_at: new Date().toISOString(),
      });
      policies.push(policy);
      return json(policy, 201);
    }),
    http.delete("/api/v1/insurance/policies/:id", ({ params }) => {
      const at = policies.findIndex((p) => p.id === params.id);
      if (at < 0) return error(404, "not_found");
      policies.splice(at, 1);
      return new HttpResponse(null, { status: 204 });
    }),
    http.get("/api/v1/contracts/:id/insurance", ({ params }) => {
      if (!contracts.some((c) => c.id === params.id)) return error(404, "not_found");
      return json(insuranceOut(String(params.id), needs, policies));
    }),
    http.post("/api/v1/contracts/:id/insurance", async ({ request, params }) => {
      const id = String(params.id);
      if (!contracts.some((c) => c.id === id)) return error(404, "not_found");
      const body = (await request.json()) as InsuranceRequirementIn;
      if (needs.some((n) => n.contract_id === id && n.kind === body.kind))
        return error(409, "conflict");
      needs.push({
        id: crypto.randomUUID(),
        contract_id: id,
        kind: body.kind,
        minimum_amount: Number(body.minimum_amount).toFixed(2),
      });
      return json(insuranceOut(id, needs, policies), 201);
    }),
    http.delete("/api/v1/contracts/:id/insurance/:needId", ({ params }) => {
      const at = needs.findIndex((n) => n.id === params.needId && n.contract_id === params.id);
      if (at < 0) return error(404, "not_found");
      needs.splice(at, 1);
      return new HttpResponse(null, { status: 204 });
    }),
  ];
  return {
    handlers,
    offers,
    contracts,
    accepted,
    undone,
    terms,
    reminders,
    timesheets,
    invoices,
    policies,
    needs,
    startSwitch,
  };
}
