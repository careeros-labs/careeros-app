import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, delay, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { makePerson, peopleApi } from "../../mocks/contacts";
import { renderScreens, server } from "../../mocks/test-server";
import { ContactPage } from "./contact-page";
import { ContactsScreen } from "./contacts-screen";

const application = makeApplication();
const screens = {
  "/network/contacts": ContactsScreen,
  "/network/contacts/:contactId": ContactPage,
};

/** An in-memory contacts API holding `people`, and one application to link. */
function api(...people: ReturnType<typeof makePerson>[]) {
  const fake = peopleApi((id) => (id === application.id ? application.job : undefined));
  fake.people.push(...people);
  server.use(
    ...fake.handlers,
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([application]))),
  );
  return fake;
}

function fill(scope: HTMLElement, label: string, value: string) {
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
}

afterEach(() => vi.restoreAllMocks());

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

describe("Contact page", () => {
  it("shows one person, changes the notes and sends the loaded version", async () => {
    const fake = api(makePerson({ version: 4 }));
    renderScreens(screens, "/network/contacts");
    fireEvent.click(await screen.findByRole("link", { name: "Priya Raman" }));

    expect(await screen.findByRole("heading", { name: "Priya Raman" })).toBeTruthy();
    expect(screen.getByText("Vendor rep · Bench sales recruiter at Example Staffing")).toBeTruthy();
    expect(screen.getByRole("link", { name: "LinkedIn profile" }).getAttribute("href")).toBe(
      "https://www.linkedin.com/in/priya-example",
    );
    expect(screen.getByText("Added by you")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Edit contact" });
    fill(form, "Notes (only you see them)", "Asked for my rate.");
    fireEvent.click(within(form).getByRole("button", { name: "Save contact" }));

    expect(await screen.findByText("Asked for my rate.")).toBeTruthy();
    expect(fake.people[0]?.version).toBe(5);
  });

  it("says so when the contact changed elsewhere", async () => {
    api(makePerson({ version: 2 }));
    server.use(
      http.patch("/api/v1/contacts/:id", () =>
        HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 }),
      ),
    );
    renderScreens(screens, `/network/contacts/${makePerson().id}`);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Edit contact" });
    fireEvent.click(within(form).getByRole("button", { name: "Save contact" }));
    expect(
      await within(form).findByText(
        "This changed in another tab or device. Reload to see the latest.",
      ),
    ).toBeTruthy();
  });

  it("links an application and unlinks it again", async () => {
    const fake = api(makePerson());
    renderScreens(screens, `/network/contacts/${makePerson().id}`);
    const linked = await screen.findByRole("region", { name: "Applications with Priya Raman" });
    expect(await within(linked).findByText("No applications linked yet.")).toBeTruthy();

    fill(linked, "Application", application.id);
    fireEvent.click(within(linked).getByRole("button", { name: "Link" }));
    expect(await within(linked).findByRole("link", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(fake.sent.at(-1)).toEqual({ application_ids: [application.id] });

    fireEvent.click(within(linked).getByRole("button", { name: "Unlink Senior Data Engineer" }));
    expect(await within(linked).findByText("No applications linked yet.")).toBeTruthy();
    expect(fake.sent.at(-1)).toEqual({ application_ids: [] });
  });

  it("deletes the contact after the user confirms and goes back to the list", async () => {
    const fake = api(makePerson());
    const asked: string[] = [];
    Object.assign(window, { confirm: (text: string) => asked.push(text) > 0 });
    renderScreens(screens, `/network/contacts/${makePerson().id}`);
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    await waitFor(() =>
      expect(screen.getByLabelText("Address").textContent).toBe("/network/contacts"),
    );
    expect(fake.people).toHaveLength(0);
    expect(asked).toEqual(["Delete Priya Raman from your contacts?"]);
  });

  it("says when the contact does not exist", async () => {
    api();
    renderScreens(screens, "/network/contacts/0193b0a0-0000-7000-8000-0000000000ff");
    expect(await screen.findByText("This contact was not found.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to contacts" })).toBeTruthy();
  });
});
