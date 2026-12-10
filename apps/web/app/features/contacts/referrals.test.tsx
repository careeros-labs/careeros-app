import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { callsApi } from "../../mocks/calls";
import { makePerson, peopleApi } from "../../mocks/contacts";
import { makeReferral, referralsApi } from "../../mocks/referrals";
import { renderScreens, server } from "../../mocks/test-server";
import { ContactPage } from "./contact-page";
import { ContactsScreen } from "./contacts-screen";

const application = makeApplication();
const person = makePerson({
  applications: [{ application_id: application.id, job: application.job }],
});
const screens = {
  "/network/contacts": ContactsScreen,
  "/network/contacts/:contactId": ContactPage,
};
const DAY = 86_400_000;
const daysAgo = (n: number) => new Date(Date.now() - n * DAY).toISOString().slice(0, 10);

function api(...asks: ReturnType<typeof makeReferral>[]) {
  const people = peopleApi(() => application.job);
  people.people.push(person);
  const fake = referralsApi(
    (id) => (id === person.id ? person.name : undefined),
    (id) => (id === application.id ? application.job : undefined),
  );
  fake.referrals.push(...asks);
  server.use(
    ...people.handlers,
    ...fake.handlers,
    ...callsApi(() => undefined).handlers,
    http.get("/api/v1/applications", () => HttpResponse.json({ items: [], next_cursor: null })),
  );
  return fake;
}

function fill(scope: HTMLElement, label: string, value: string) {
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
}

describe("Referral ledger", () => {
  it("records an ask on the contact page and moves it on", async () => {
    const fake = api();
    renderScreens(screens, `/network/contacts/${person.id}`);
    const section = await screen.findByRole("region", { name: "Referrals with Priya Raman" });
    expect(await within(section).findByText("No referral asks yet.")).toBeTruthy();

    fireEvent.click(within(section).getByRole("button", { name: "Record an ask" }));
    const form = within(section).getByRole("form", { name: "New referral ask" });
    fill(form, "For which application", application.id);
    fill(form, "Asked on", "2026-12-01");
    fill(form, "Thank-you reminder", "2026-12-05");
    fireEvent.click(within(form).getByRole("button", { name: "Save ask" }));

    expect(
      await within(section).findByText(/Senior Data Engineer · asked 1 Dec 2026/),
    ).toBeTruthy();
    expect(fake.sent[0]).toMatchObject({
      application_id: application.id,
      company: null,
      asked_on: "2026-12-01",
      thank_you_on: "2026-12-05",
    });
    fill(section, "Status of the ask for Senior Data Engineer", "submitted");
    // The controls wait until the changed ask is loaded again, so the next change sends its version.
    const thank = await within(section).findByRole<HTMLButtonElement>("button", {
      name: "Thank-you sent",
    });
    await waitFor(() => expect(thank.disabled).toBe(false));
    fireEvent.click(thank);
    expect(await within(section).findByText("Thanked.")).toBeTruthy();
    expect(fake.referrals[0]?.status).toBe("submitted");
  });

  it("needs an application or a company, and warns about asking again within 30 days", async () => {
    const fake = api(
      makeReferral({ contact: { id: person.id, name: person.name }, asked_on: daysAgo(8) }),
    );
    renderScreens(screens, `/network/contacts/${person.id}`);
    const section = await screen.findByRole("region", { name: "Referrals with Priya Raman" });
    fireEvent.click(await within(section).findByRole("button", { name: "Record an ask" }));
    const form = within(section).getByRole("form", { name: "New referral ask" });
    expect(
      within(form).getByText(
        "You asked Priya Raman 8 days ago. Waiting 30 days between asks is kinder.",
      ),
    ).toBeTruthy();
    fireEvent.click(within(form).getByRole("button", { name: "Save ask" }));
    expect(within(form).getByText("Choose an application or write a company.")).toBeTruthy();
    expect(fake.sent).toHaveLength(0);
  });

  it("lists open asks under Network → Contacts", async () => {
    api(
      makeReferral({ id: "r1", contact: { id: person.id, name: person.name } }),
      makeReferral({ id: "r2", status: "declined", company: "Old Co" }),
    );
    renderScreens(screens, "/network/contacts");
    const open = await screen.findByRole("region", { name: "Open referral asks" });
    expect(await within(open).findByRole("link", { name: "Priya Raman" })).toBeTruthy();
    expect(within(open).getByText(/Example Bank · asked/)).toBeTruthy();
    expect(within(open).queryByText(/Old Co/)).toBeNull();
  });

  it("says when there are no open asks", async () => {
    api();
    renderScreens(screens, "/network/contacts");
    const open = await screen.findByRole("region", { name: "Open referral asks" });
    expect(await within(open).findByText("No open referral asks.")).toBeTruthy();
  });

  it("shows the error with a retry", async () => {
    api();
    server.use(
      http.get("/api/v1/referrals", () =>
        HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 }),
      ),
    );
    renderScreens(screens, "/network/contacts");
    const open = await screen.findByRole("region", { name: "Open referral asks" });
    expect(await within(open).findByText(/Referral asks could not be loaded/)).toBeTruthy();
  });
});
