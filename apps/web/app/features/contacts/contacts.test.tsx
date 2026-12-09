import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it } from "vitest";

import { makePerson, peopleApi } from "../../mocks/contacts";
import { renderScreens, server } from "../../mocks/test-server";
import { ContactsScreen } from "./contacts-screen";

const screens = {
  "/network/contacts": ContactsScreen,
};

/** An in-memory contacts API holding `people`. */
function api(...people: ReturnType<typeof makePerson>[]) {
  const fake = peopleApi(() => undefined);
  fake.people.push(...people);
  server.use(...fake.handlers);
  return fake;
}

function fill(scope: HTMLElement, label: string, value: string) {
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
}

describe("Contacts list", () => {
  it("shows loading, then says there is nobody yet", async () => {
    api();
    server.use(
      http.get("/api/v1/contacts", async () => {
        await delay(50);
        return HttpResponse.json({ items: [], next_cursor: null });
      }),
    );
    renderScreens(screens, "/network/contacts");
    expect(await screen.findByText("Loading contacts…")).toBeTruthy();
    expect(await screen.findByText(/No contacts yet/)).toBeTruthy();
  });

  it("says when the list could not load and tries again", async () => {
    const fake = api(makePerson());
    let fail = true;
    server.use(
      http.get("/api/v1/contacts", () =>
        fail
          ? HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 })
          : HttpResponse.json({ items: fake.people, next_cursor: null }),
      ),
    );
    renderScreens(screens, "/network/contacts");
    expect(await screen.findByText(/Contacts could not be loaded/)).toBeTruthy();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: "Priya Raman" })).toBeTruthy();
  });

  it("adds a contact; a double click on Save sends it once", async () => {
    const fake = api();
    renderScreens(screens, "/network/contacts");
    fireEvent.click(await screen.findByRole("button", { name: "Add a contact" }));
    const form = screen.getByRole("form", { name: "New contact" });
    fill(form, "Name", "Sam Ortiz");
    fill(form, "Who they are", "recruiter");
    fill(form, "Company or vendor", "Example Staffing");
    fill(form, "Email", "sam@example.com");
    const save = within(form).getByRole("button", { name: "Save contact" });
    fireEvent.click(save);
    fireEvent.click(save);

    const table = await screen.findByRole("table", { name: "Contacts" });
    expect(await within(table).findByRole("link", { name: "Sam Ortiz" })).toBeTruthy();
    expect(within(table).getByText("Recruiter")).toBeTruthy();
    expect(fake.sent).toHaveLength(1);
    expect(fake.sent[0]).toMatchObject({ name: "Sam Ortiz", role: "recruiter", phone: null });
  });

  it("says what to fix and sends nothing", async () => {
    const fake = api();
    renderScreens(screens, "/network/contacts");
    fireEvent.click(await screen.findByRole("button", { name: "Add a contact" }));
    const form = screen.getByRole("form", { name: "New contact" });
    fill(form, "Email", "not-an-email");
    fill(form, "LinkedIn URL", "https://example.com/in/sam");
    fireEvent.click(within(form).getByRole("button", { name: "Save contact" }));

    expect(within(form).getByText("Enter a name.")).toBeTruthy();
    expect(within(form).getByText("Choose who they are to you.")).toBeTruthy();
    expect(within(form).getByText("Enter a valid email address or leave it blank.")).toBeTruthy();
    expect(within(form).getByText(/Use a linkedin.com link/)).toBeTruthy();
    expect(within(form).getByLabelText("Name").getAttribute("aria-invalid")).toBe("true");
    expect(fake.sent).toHaveLength(0);
  });
});
