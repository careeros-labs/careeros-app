import { type RtrIn, getExportRtrsUrl } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { RISKY, UNKNOWN_TRUST, makeRtr, makeVendor, networkApi } from "../../mocks/network";
import { renderScreens, server } from "../../mocks/test-server";
import { NetworkPage } from "./network-page";

const held = makeRtr({ vendor: "Arjun Staffing", end_client: "Example Bank" });

function api() {
  const fake = networkApi();
  server.use(...fake.handlers);
  return fake;
}

function open(path = "/network?tab=rtr") {
  return renderScreens({ "/network": NetworkPage }, path);
}

function fill(scope: HTMLElement, label: string, value: string) {
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
}

/** Opens "Log an RTR", fills the second vendor for Ravi's Example Bank opening and presses Save. */
async function logRtr(vendor = "Meera Tech") {
  fireEvent.click(await screen.findByRole("button", { name: "Log an RTR" }));
  const form = screen.getByRole("form", { name: "Log an RTR" });
  fill(form, "Vendor", vendor);
  fill(form, "Job title", "Senior Data Engineer");
  fill(form, "End client", "Example Bank");
  fireEvent.click(within(form).getByRole("button", { name: "Save RTR" }));
  return form;
}

describe("RTR ledger", () => {
  it("checks before saving, then logs the RTR once with an Idempotency-Key", async () => {
    const fake = api();
    open();
    expect(await screen.findByText(/No RTRs yet/)).toBeTruthy();

    await logRtr();

    expect(await screen.findByRole("heading", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(fake.checked).toEqual([
      {
        vendor: "Meera Tech",
        title: "Senior Data Engineer",
        end_client: "Example Bank",
        rate_per_hour: null,
        rtr_text: null,
      },
    ]);
    expect(fake.created).toHaveLength(1);
    expect(fake.created[0]?.key).toMatch(/^[0-9a-f-]{36}$/);
    expect(fake.created[0]?.body).toMatchObject({ vendor: "Meera Tech", blanket: false });
    expect(screen.queryByRole("form", { name: "Log an RTR" })).toBeNull();
  });

  it("explains RTR in plain words and links the CSV download", async () => {
    api();
    open();
    expect(
      await screen.findByText(
        /Right to represent: the vendor's permission to submit you for a job/,
      ),
    ).toBeTruthy();
    const link = screen.getByRole("link", { name: "Download RTR list (CSV)" });
    expect(link.getAttribute("href")).toBe(getExportRtrsUrl());
    expect(link.hasAttribute("download")).toBe(true);
  });

  it("shows who holds the same opening and offers only Keep when it cannot be overridden", async () => {
    const fake = api();
    server.use(
      http.post("/api/v1/rtr/check", () =>
        HttpResponse.json({
          conflicts: [held],
          blocked: true,
          client_unknown: false,
          vendor_trust: UNKNOWN_TRUST,
        }),
      ),
    );
    open();
    await logRtr();

    const notice = await screen.findByRole("alertdialog", {
      name: "Another vendor holds this job",
    });
    expect(within(notice).getByText("Arjun Staffing")).toBeTruthy();
    expect(within(notice).queryByRole("button", { name: "Log it anyway" })).toBeNull();
    expect(within(notice).queryByLabelText(/Why log a second vendor/)).toBeNull();
    fireEvent.click(within(notice).getByRole("button", { name: "Keep Arjun Staffing" }));

    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.queryByRole("form", { name: "Log an RTR" })).toBeNull();
    expect(fake.created).toHaveLength(0);
  });

  it("lets a similar opening be logged anyway, but only with a reason", async () => {
    const fake = api();
    fake.rtrs.push(held);
    open();
    await logRtr();

    const notice = await screen.findByRole("alertdialog", {
      name: "Maybe the same job",
    });
    expect(within(notice).getByRole("button", { name: "Keep Arjun Staffing" })).toBeTruthy();
    fireEvent.click(within(notice).getByRole("button", { name: "Log it anyway" }));
    expect(await within(notice).findByText("Write why, so you remember later.")).toBeTruthy();
    expect(fake.created).toHaveLength(0);

    fill(notice, "Why log a second vendor? (needed)", "Different team at Example Bank");
    fireEvent.click(within(notice).getByRole("button", { name: "Log it anyway" }));

    await waitFor(() => expect(fake.created).toHaveLength(1));
    expect(fake.created[0]?.body.override_reason).toBe("Different team at Example Bank");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });

  it("shows the same notice when saving answers 409 rtr_conflict", async () => {
    const fake = api();
    server.use(
      http.post("/api/v1/rtr", () =>
        HttpResponse.json(
          {
            error: {
              code: "rtr_conflict",
              message: "",
              details: { ...held, rtr_id: held.id, can_override: false },
            },
          },
          { status: 409 },
        ),
      ),
    );
    open();
    await logRtr();

    const notice = await screen.findByRole("alertdialog", {
      name: "Another vendor holds this job",
    });
    expect(within(notice).getByRole("button", { name: "Keep Arjun Staffing" })).toBeTruthy();
    expect(within(notice).queryByRole("button", { name: "Log it anyway" })).toBeNull();
    expect(fake.rtrs).toHaveLength(0);
  });

  it("warns about a vendor marked avoid, with its reason, and still lets you log it", async () => {
    const fake = api();
    fake.vendors.push(
      makeVendor({ name: "Meera Tech", avoid: true, avoid_reason: "Paid late twice" }),
    );
    open();
    await logRtr();

    const notice = await screen.findByRole("alertdialog", { name: "You marked this vendor avoid" });
    expect(within(notice).getByText(/Paid late twice/)).toBeTruthy();
    fireEvent.click(within(notice).getByRole("button", { name: "Log it anyway" }));

    await waitFor(() => expect(fake.created).toHaveLength(1));
    expect(fake.created[0]?.body.override_reason ?? null).toBeNull();
  });

  it("names each matched fact of a same-job fingerprint, and still lets you log it", async () => {
    const fake = api();
    server.use(
      http.post("/api/v1/rtr/check", () =>
        HttpResponse.json({
          conflicts: [],
          blocked: false,
          client_unknown: false,
          vendor_trust: UNKNOWN_TRUST,
          same_job_hints: [
            {
              rtr_id: "00000000-0000-4000-8000-000000000009",
              vendor: "Arjun Staffing",
              signed_at: "2026-12-08T12:00:00Z",
              days_apart: 2,
              facts: [
                { fact: "End client", ours: "Example Bank", theirs: "Example Bank" },
                { fact: "Rate", ours: "$68/hr", theirs: "$70/hr" },
              ],
            },
          ],
        }),
      ),
    );
    open();
    await logRtr();

    const notice = await screen.findByRole("alertdialog", {
      name: "Another vendor may have sent you for this job",
    });
    expect(within(notice).getByText("Arjun Staffing")).toBeTruthy();
    expect(within(notice).getByText(/2 days ago that matches on/)).toBeTruthy();
    expect(within(notice).getByText(/Rate:/).textContent).toBe("Rate: $68/hr (theirs: $70/hr)");
    expect(within(notice).getByText(/ask the vendor to confirm/i)).toBeTruthy();
    expect(within(notice).queryByLabelText(/Why log a second vendor/)).toBeNull();
    fireEvent.click(within(notice).getByRole("button", { name: "Log it anyway" }));
    await waitFor(() => expect(fake.created).toHaveLength(1));
  });

  it("shows the old same-client warning and the same-job facts as one block", async () => {
    const fake = api();
    server.use(
      http.post("/api/v1/rtr/check", () =>
        HttpResponse.json({
          conflicts: [
            {
              vendor: "Arjun Staffing",
              end_client: "Example Bank",
              signed_at: "2026-12-08T12:00:00Z",
              title: "Senior Data Engineer",
            },
          ],
          blocked: false,
          client_unknown: false,
          vendor_trust: UNKNOWN_TRUST,
          same_job_hints: [
            {
              rtr_id: "00000000-0000-4000-8000-000000000009",
              vendor: "Arjun Staffing",
              signed_at: "2026-12-08T12:00:00Z",
              days_apart: 2,
              facts: [{ fact: "End client", ours: "Example Bank", theirs: "Example Bank" }],
            },
          ],
        }),
      ),
    );
    open();
    await logRtr();

    const notice = await screen.findByRole("alertdialog", {
      name: "Another vendor may have sent you for this job",
    });
    expect(screen.getAllByRole("alertdialog")).toHaveLength(1);
    expect(within(notice).getAllByText("Arjun Staffing")).toHaveLength(1);
    expect(within(notice).queryByText(/already holds your RTR/)).toBeNull();
    fireEvent.click(within(notice).getByRole("button", { name: "Log it anyway" }));
    expect(await within(notice).findByText("Write why, so you remember later.")).toBeTruthy();
    expect(fake.created).toHaveLength(0);
  });

  it("warns about a risky vendor with its trust line, and still lets you log it", async () => {
    const fake = api();
    fake.trust.set("meera tech", RISKY);
    open();
    await logRtr();

    const notice = await screen.findByRole("alertdialog", { name: "Check this vendor first" });
    expect(within(notice).getByText(RISKY.summary)).toBeTruthy();
    fireEvent.click(within(notice).getByRole("button", { name: "Log it anyway" }));

    await waitFor(() => expect(fake.created).toHaveLength(1));
  });

  it("sends the same key again for the same RTR and a new key once it changes", async () => {
    const fake = api();
    let fail = 2;
    server.use(
      http.post("/api/v1/rtr", async ({ request }) => {
        if (fail-- <= 0) return undefined;
        fake.created.push({
          body: (await request.clone().json()) as RtrIn,
          key: request.headers.get("Idempotency-Key"),
        });
        return HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 });
      }),
    );
    open();
    const form = await logRtr();
    expect(await within(form).findByText("Could not log the RTR. Try again.")).toBeTruthy();
    fireEvent.click(within(form).getByRole("button", { name: "Save RTR" }));
    await waitFor(() => expect(fake.created).toHaveLength(2));
    fill(form, "Notes", "Spoke to Sam");
    fireEvent.click(within(form).getByRole("button", { name: "Save RTR" }));
    await waitFor(() => expect(fake.created).toHaveLength(3));

    const [first, again, changed] = fake.created.map((c) => c.key);
    expect(again).toBe(first);
    expect(changed).not.toBe(first);
  });

  it("says so in plain words when a key comes back with other details", async () => {
    api();
    server.use(
      http.post("/api/v1/rtr", () =>
        HttpResponse.json(
          { error: { code: "idempotency_key_reused", message: "" } },
          { status: 422 },
        ),
      ),
    );
    open();
    const form = await logRtr();
    expect(
      await within(form).findByText(
        "This RTR was already sent with other details. Check the list before trying again.",
      ),
    ).toBeTruthy();
  });

  it("withdraws an RTR only after a second click", async () => {
    const fake = api();
    fake.rtrs.push(held);
    open();

    const row = await screen.findByRole("article", { name: "Senior Data Engineer" });
    fireEvent.click(within(row).getByRole("button", { name: "Withdraw" }));
    expect(fake.patched).toEqual([]);
    fireEvent.click(within(row).getByRole("button", { name: "Yes, withdraw" }));

    await waitFor(() => expect(fake.patched).toEqual([{ status: "withdrawn" }]));
    expect(await within(row).findByText("Withdrawn")).toBeTruthy();
  });

  it("keeps the filters in the URL, sends them, and loads more pages", async () => {
    const fake = api();
    const asked: URLSearchParams[] = [];
    server.events.on("request:start", ({ request }) => {
      const url = new URL(request.url);
      if (url.pathname === "/api/v1/rtr") asked.push(url.searchParams);
    });
    fake.rtrs.push(
      ...Array.from({ length: 26 }, (_, n) =>
        makeRtr({
          id: `0193b0a0-0000-7000-8000-${String(n).padStart(12, "0")}`,
          title: `Role ${n}`,
        }),
      ),
    );
    open("/network?tab=rtr&status=active&vendor=arjun&client=bank");

    expect(await screen.findAllByRole("article")).toHaveLength(25);
    expect(asked[0]?.get("status")).toBe("active");
    expect(asked[0]?.get("vendor")).toBe("arjun");
    expect(asked[0]?.get("end_client")).toBe("bank"); // CO-RTR-05: vendor, client and status
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(26));

    fireEvent.click(screen.getByRole("button", { name: "Expired" }));
    expect(screen.getByLabelText("Address").textContent).toBe(
      "/network?tab=rtr&status=expired&vendor=arjun&client=bank",
    );
    expect(await screen.findByText("No RTRs match these filters.")).toBeTruthy();
    server.events.removeAllListeners();
  });
});

describe("Vendors", () => {
  it("lists vendors with their scorecard from the RTR ledger", async () => {
    const fake = api();
    fake.vendors.push(makeVendor());
    fake.rtrs.push(
      held,
      makeRtr({
        id: "0193b0a0-0000-7000-8000-0000000000a2",
        end_client: "Lina Health",
        rate_per_hour: "80.00",
        status: "withdrawn",
        signed_at: "2027-04-02T12:00:00Z",
      }),
    );
    open("/network");

    const card = await screen.findByRole("article", { name: "Arjun Staffing" });
    expect(within(card).getByText("Open RTRs: 1 · last RTR 2 Apr 2027")).toBeTruthy();
    expect(within(card).getByText("$70–$80/hr · from your RTRs, last 2 Apr 2027")).toBeTruthy();
    // The full scorecard is on the vendor's own page.
    fireEvent.click(within(card).getByRole("link", { name: "Arjun Staffing" }));
    expect(await screen.findByText("2 RTRs · 1 active")).toBeTruthy();
    expect(screen.getByText("Example Bank, Lina Health")).toBeTruthy();
    expect(screen.getByText("1 Mar 2027 – 2 Apr 2027")).toBeTruthy();
  });

  it("shows how many of a vendor's submissions got an answer, with a percent only from 30", async () => {
    const fake = api();
    const card = makeVendor().scorecard;
    const rate = (replies: number, of: number, text: string, share: number | null) => ({
      numerator: replies,
      denominator: of,
      rate: share,
      wilson_low: of >= 5 ? 0.2 : null,
      wilson_high: of >= 5 ? 0.5 : null,
      enough_data: share !== null,
      maturity: "final" as const,
      text,
    });
    fake.vendors.push(
      makeVendor({
        scorecard: { ...card, submissions: 2, replies: 1, reply_rate: rate(1, 2, "1 of 2", null) },
      }),
      makeVendor({
        id: "0193b0a0-0000-7000-8000-0000000000b2",
        name: "Lakeside Talent",
        scorecard: {
          ...card,
          submissions: 36,
          replies: 12,
          reply_rate: rate(12, 36, "33% (20-50%)", 12 / 36),
        },
      }),
    );
    fake.rtrs.push(
      held,
      makeRtr({ id: "0193b0a0-0000-7000-8000-0000000000a3", vendor: "Lakeside Talent" }),
    );
    open("/network");

    const arjun = await screen.findByRole("article", { name: "Arjun Staffing" });
    expect(within(arjun).getByText("Your history: 1 of 2 submissions answered")).toBeTruthy();
    const lakeside = screen.getByRole("article", { name: "Lakeside Talent" });
    expect(
      within(lakeside).getByText("Your history: 12 of 36 submissions answered · 33% (20-50%)"),
    ).toBeTruthy();
  });

  it("filters to avoided vendors through the URL", async () => {
    const fake = api();
    fake.vendors.push(
      makeVendor(),
      makeVendor({
        id: "0193b0a0-0000-7000-8000-0000000000b2",
        name: "Meera Tech",
        avoid: true,
        avoid_reason: "Paid late",
      }),
    );
    open("/network");
    expect(await screen.findByRole("article", { name: "Arjun Staffing" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Avoided only" }));
    expect(screen.getByLabelText("Address").textContent).toBe("/network?avoid=1");
    await waitFor(() =>
      expect(screen.queryByRole("article", { name: "Arjun Staffing" })).toBeNull(),
    );
    expect(await screen.findByText("You marked avoid: Paid late")).toBeTruthy();
  });

  it("adds a vendor, then marks it avoid with a reason", async () => {
    const fake = api();
    open("/network");
    fireEvent.click(await screen.findByRole("button", { name: "Add a vendor" }));
    const form = screen.getByRole("form", { name: "Add a vendor" });
    fill(form, "Name", "Priya Consulting");
    fill(form, "Kind", "consulting_firm");
    fireEvent.click(within(form).getByRole("button", { name: "Save vendor" }));

    const card = await screen.findByRole("article", { name: "Priya Consulting" });
    expect(within(card).getByText("Consulting firm")).toBeTruthy();
    expect(within(card).getByText("No RTRs yet")).toBeTruthy();

    fireEvent.click(within(card).getByRole("button", { name: "Edit Priya Consulting" }));
    const edit = screen.getByRole("form", { name: "Edit Priya Consulting" });
    fireEvent.click(within(edit).getByLabelText("Avoid this vendor"));
    fill(edit, "Why avoid?", "Asked for my SSN early");
    fireEvent.click(within(edit).getByRole("button", { name: "Save vendor" }));

    expect(await screen.findByText("You marked avoid: Asked for my SSN early")).toBeTruthy();
    expect(fake.vendors[0]).toMatchObject({ avoid: true, avoid_reason: "Asked for my SSN early" });
  });

  it("opens a vendor and shows its RTRs", async () => {
    const fake = api();
    fake.vendors.push(makeVendor({ notes: "Replies the same day" }));
    fake.rtrs.push(held);
    open("/network");

    fireEvent.click(await screen.findByRole("link", { name: "Arjun Staffing" }));
    expect(screen.getByLabelText("Address").textContent).toBe(
      `/network?vendor=${fake.vendors[0]?.id}`,
    );
    const name = await screen.findByRole("heading", { level: 2, name: "Arjun Staffing" });
    expect(name.querySelector("[aria-hidden]")?.textContent).toBe("AS"); // the company tile
    expect(screen.getByText("Replies the same day")).toBeTruthy();
    expect(await screen.findByRole("article", { name: "Senior Data Engineer" })).toBeTruthy();
  });

  it("shows the vendor's trust line on its page", async () => {
    const fake = api();
    fake.vendors.push(makeVendor());
    fake.trust.set("arjun staffing", RISKY);
    open(`/network?vendor=${fake.vendors[0]?.id}`);

    expect(await screen.findByText(RISKY.summary)).toBeTruthy();
  });

  it("says plainly when the trust line could not be checked", async () => {
    const fake = api();
    fake.vendors.push(makeVendor());
    server.use(
      http.get("/api/v1/network/vendors/:id/trust", () =>
        HttpResponse.json(
          { error: { code: "internal", message: "", details: {} } },
          { status: 500 },
        ),
      ),
    );
    open(`/network?vendor=${fake.vendors[0]?.id}`);

    expect(await screen.findByText("Trust could not be checked.")).toBeTruthy();
  });
});
