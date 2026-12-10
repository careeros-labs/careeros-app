import type {
  ApplicationJobOut,
  ReferralIn,
  ReferralOut,
  ReferralUpdateIn,
} from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Fictional referral asks for the mock API and the tests.
export function makeReferral(overrides: Partial<ReferralOut> = {}): ReferralOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000r1",
    contact: { id: "0193b0a0-0000-7000-8000-0000000000c1", name: "Priya Raman" },
    application: null,
    company: "Example Bank",
    asked_on: "2026-12-01",
    status: "asked",
    note: null,
    thank_you_on: null,
    thanked_at: null,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
    version: 1,
    ...overrides,
  };
}

const isOpen = (r: ReferralOut) =>
  r.status === "asked" || r.status === "agreed" || (!!r.thank_you_on && !r.thanked_at);

/** Referral endpoints that keep asks in memory and behave like the API (newest ask first). */
export function referralsApi(
  nameOf: (contactId: string) => string | undefined,
  jobOf: (applicationId: string) => ApplicationJobOut | undefined,
) {
  const referrals: ReferralOut[] = [];
  const sent: (ReferralIn | ReferralUpdateIn)[] = [];
  const handlers = [
    http.get("/api/v1/referrals", ({ request }) => {
      const url = new URL(request.url);
      const contact = url.searchParams.get("contact_id");
      const items = referrals
        .filter((r) => !contact || r.contact.id === contact)
        .filter((r) => url.searchParams.get("open") !== "true" || isOpen(r))
        .sort((a, b) => b.asked_on.localeCompare(a.asked_on));
      return HttpResponse.json({ items });
    }),
    http.post("/api/v1/contacts/:id/referrals", async ({ request, params }) => {
      const body = (await request.json()) as ReferralIn;
      sent.push(body);
      const id = String(params.id);
      const job = body.application_id ? jobOf(body.application_id) : undefined;
      const made = makeReferral({
        ...body,
        id: crypto.randomUUID(),
        contact: { id, name: nameOf(id) ?? "" },
        application:
          job && body.application_id ? { application_id: body.application_id, job } : null,
        company: body.company ?? null,
        status: body.status ?? "asked",
        note: body.note ?? null,
        thank_you_on: body.thank_you_on ?? null,
      });
      referrals.push(made);
      return HttpResponse.json(made, { status: 201 });
    }),
    http.patch("/api/v1/referrals/:id", async ({ request, params }) => {
      const at = referrals.findIndex((r) => r.id === params.id);
      const current = referrals[at];
      if (!current) {
        return HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });
      }
      if (request.headers.get("If-Match") !== `"${current.version}"`) {
        return HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
      }
      const body = (await request.json()) as ReferralUpdateIn;
      sent.push(body);
      const { thanked, ...fields } = body;
      const next = {
        ...current,
        ...fields,
        thanked_at:
          thanked === undefined ? current.thanked_at : thanked ? new Date().toISOString() : null,
        version: current.version + 1,
      } as ReferralOut;
      referrals[at] = next;
      return HttpResponse.json(next);
    }),
  ];
  return { handlers, referrals, sent };
}
