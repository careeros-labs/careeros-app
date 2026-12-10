import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makePerson, peopleApi } from "../../mocks/contacts";
import { renderScreens, server } from "../../mocks/test-server";
import { ContactsScreen } from "./contacts-screen";

// A fake export, written here: LinkedIn puts note lines above the header.
const CSV = [
  "Notes:",
  '"When exporting your connection data, some emails are missing."',
  "",
  "First Name,Last Name,URL,Email Address,Company,Position,Connected On",
  "Sam,Ortiz,https://www.linkedin.com/in/sam-example,,Acme,Recruiter,01 Jan 2023",
  "Priya,Raman,https://www.linkedin.com/in/priya-example,,Example Staffing,Recruiter,12 Mar 2024",
  ",,https://www.linkedin.com/in/nobody,,,,01 Jan 2023",
].join("\n");

function api() {
  const people = peopleApi(() => undefined);
  people.people.push(makePerson());
  server.use(...people.handlers);
  return people;
}

async function choose(content: string, name = "Connections.csv") {
  renderScreens({ "/network/contacts": ContactsScreen }, "/network/contacts");
  fireEvent.click(await screen.findByRole("button", { name: "Import from LinkedIn" }));
  const region = screen.getByRole("region", { name: "Import from LinkedIn" });
  const file = new File([content], name, { type: "text/csv" });
  fireEvent.change(within(region).getByLabelText(/Connections.csv/), { target: { files: [file] } });
  return region;
}

describe("LinkedIn Connections import", () => {
  it("previews the rows first and imports only the new ones on Confirm", async () => {
    const people = api();
    const region = await choose(CSV);
    expect(
      await within(region).findByText("1 new, 1 already a contact, 1 cannot be imported."),
    ).toBeTruthy();
    const table = within(region).getByRole("table", { name: "Rows in the file" });
    expect(within(table).getByText("Already a contact.")).toBeTruthy();
    expect(within(table).getByText("No name in this row.")).toBeTruthy();
    expect(people.people).toHaveLength(1); // nothing is created before Confirm

    fireEvent.click(within(region).getByRole("button", { name: "Import 1 new contact" }));
    expect(await within(region).findByText("Added 1 contact.")).toBeTruthy();
    expect(people.people.map((p) => p.name)).toContain("Sam Ortiz");
    expect(await screen.findByRole("link", { name: "Sam Ortiz" })).toBeTruthy();
  });

  it("says when the file is not a Connections.csv", async () => {
    api();
    const region = await choose("Name,Phone\nRavi,1\n", "other.csv");
    expect(
      await within(region).findByText(/This is not a LinkedIn Connections.csv file/),
    ).toBeTruthy();
  });

  it("refuses a file over 2 MB before sending it", async () => {
    let sent = 0;
    api();
    server.use(
      http.post("/api/v1/contacts/import/linkedin/preview", () => {
        sent += 1;
        return HttpResponse.json({});
      }),
    );
    const region = await choose("x".repeat(2_000_001));
    expect(within(region).getByText("The file is larger than 2 MB.")).toBeTruthy();
    expect(sent).toBe(0);
  });
});
