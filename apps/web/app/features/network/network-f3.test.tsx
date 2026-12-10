import type { PersonOut, WarmContactsOut } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makePerson } from "../../mocks/contacts";
import { makeContract } from "../../mocks/money";
import { makeRtr, makeVendor, networkApi } from "../../mocks/network";
import { renderScreens, server } from "../../mocks/test-server";
import { NetworkPage } from "./network-page";

function api() {
  const fake = networkApi();
  server.use(...fake.handlers);
  return fake;
}

function open() {
  return renderScreens({ "/network": NetworkPage }, "/network");
}

function people(items: PersonOut[]) {
  server.use(http.get("/api/v1/contacts", () => HttpResponse.json({ items, next_cursor: null })));
}

const vendor = () => screen.findByRole("article", { name: "Arjun Staffing" });

describe("Network, F3.1", () => {
  it("f3_says_plainly_that_careeros_never_signs_an_rtr_for_you", async () => {
    api();
    open();
    expect(
      await screen.findByText(
        /Vendors you work with, and every RTR you signed\. CareerOS never signs an RTR for you\./,
      ),
    ).toBeTruthy();
  });

  it("f3_a_vendor_row_shows_open_rtrs_your_own_history_and_rates_with_their_source", async () => {
    const fake = api();
    const card = makeVendor().scorecard;
    fake.vendors.push(
      makeVendor({
        // The fake API counts RTRs, rates and dates from the RTRs below; the rest stays as set.
        scorecard: {
          ...card,
          submissions: 3,
          replies: 1,
          reply_rate: { ...card.reply_rate, text: "1 of 3", enough_data: false },
        },
      }),
    );
    fake.rtrs.push(
      makeRtr({ vendor: "Arjun Staffing", rate_per_hour: "70.00" }),
      makeRtr({
        id: "0193b0a0-0000-7000-8000-0000000000a2",
        vendor: "Arjun Staffing",
        rate_per_hour: "80.00",
        status: "withdrawn",
        signed_at: "2027-04-02T12:00:00Z",
      }),
    );
    open();
    const row = await vendor();
    expect(row.textContent).toContain("Open RTRs: 1 · last RTR 2 Apr 2027");
    // Only the person's own history; never a public rating.
    expect(row.textContent).toContain("Your history: 1 of 3 submissions answered");
    expect(row.textContent).toContain("$70–$80/hr · from your RTRs, last 2 Apr 2027");
  });

  it("f3_avoid_shows_only_the_reason_the_person_wrote_and_is_not_red", async () => {
    const fake = api();
    fake.vendors.push(
      makeVendor({ avoid: true, avoid_reason: "Paid late" }),
      makeVendor({ id: "0193b0a0-0000-7000-8000-0000000000b2", name: "Meera Tech", avoid: true }),
    );
    open();
    const paid = await screen.findByText("You marked avoid: Paid late");
    expect(paid.className).not.toContain("danger");
    const meera = screen.getByRole("article", { name: "Meera Tech" });
    expect(within(meera).getByText("You marked avoid")).toBeTruthy();
  });

  it("f3_people_you_talked_to_newest_contact_first_with_a_link_to_all", async () => {
    api();
    people([
      makePerson({
        id: "0193b0a0-0000-7000-8000-0000000000c2",
        name: "Old Contact",
        last_contacted_on: "2026-10-01",
        role: "recruiter",
      }),
      makePerson({ name: "Priya Raman", last_contacted_on: "2026-12-01" }),
      makePerson({
        id: "0193b0a0-0000-7000-8000-0000000000c3",
        name: "Never Called",
        last_contacted_on: null,
        role: "recruiter",
      }),
    ]);
    open();
    const section = await screen.findByRole("region", { name: "People you talked to" });
    const names = within(section)
      .getAllByRole("listitem")
      .map((li) => li.textContent);
    expect(names[0]).toContain("Priya Raman");
    expect(names[0]).toContain("Vendor rep · Example Staffing · last contact 1 Dec 2026");
    expect(names[1]).toContain("Old Contact");
    expect(names[2]).toContain("Never Called");
    expect(names[2]).toContain("no contact logged");
    expect(within(section).getByRole("link", { name: "All people" }).getAttribute("href")).toBe(
      "/network/contacts",
    );
  });

  it("f3_warm_contacts_show_only_while_a_contract_ends_in_4_to_6_weeks", async () => {
    api();
    const contract = makeContract();
    const warm: WarmContactsOut = {
      contract_id: contract.id,
      end_date: "2027-07-31",
      ends_in_days: 35,
      in_window: true,
      items: [
        {
          name: "Priya Raman",
          firm: "Example Staffing",
          last_contact: "2026-12-01",
          why: "RTR signed 3 Mar 2026 for Example Bank",
          caution: "non_solicitation",
        },
      ],
      note: null,
    };
    server.use(
      http.get("/api/v1/contracts", () =>
        HttpResponse.json({ items: [contract], next_cursor: null }),
      ),
      http.get("/api/v1/contracts/:id/warm-contacts", () => HttpResponse.json(warm)),
    );
    open();
    const section = await screen.findByRole("region", { name: "Warm contacts" });
    expect(section.textContent).toContain("Your contract ends in 35 days");
    expect(section.textContent).toContain("Priya Raman · Example Staffing");
    expect(section.textContent).toContain("RTR signed 3 Mar 2026 for Example Bank");
    expect(section.textContent).toMatch(/non-solicitation/i);
  });

  it("f3_no_warm_contacts_section_outside_the_window", async () => {
    api();
    const contract = makeContract();
    server.use(
      http.get("/api/v1/contracts", () =>
        HttpResponse.json({ items: [contract], next_cursor: null }),
      ),
      http.get("/api/v1/contracts/:id/warm-contacts", () =>
        HttpResponse.json({
          contract_id: contract.id,
          end_date: "2027-07-31",
          ends_in_days: 200,
          in_window: false,
          items: [],
          note: null,
        }),
      ),
    );
    open();
    await screen.findByRole("region", { name: "People you talked to" });
    expect(screen.queryByRole("region", { name: "Warm contacts" })).toBeNull();
  });
});
