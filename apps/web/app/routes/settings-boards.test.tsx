import type { MailStatusOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { NO_MAILBOX, renderScreens, server } from "../mocks/test-server";
import SettingsBoards from "./settings-boards";

// The book's list of job boards (CO-BRD-01), in its order.
const BOOK_BOARDS = [
  "Dice",
  "Indeed",
  "ZipRecruiter",
  "Monster",
  "LinkedIn",
  "Wellfound",
  "Work at a Startup",
  "Glassdoor",
  "foundit",
];
// Not in the book's list, but the API reads its alert mails, so the page lists it after the book's.
const ALL_BOARDS = [...BOOK_BOARDS, "HiringCafe"];
const NO_ALERT_READER = ["Work at a Startup", "foundit"];
const CONNECTED: MailStatusOut = {
  ...NO_MAILBOX,
  connected: true,
  can_connect: true,
  provider: "google",
  address: "ravi@example.com",
  scopes: ["openid", "https://www.googleapis.com/auth/gmail.readonly"],
  connected_at: "2026-12-09T14:05:00Z",
};

function mailStatus(status: MailStatusOut) {
  server.use(http.get("/api/v1/mail/status", () => HttpResponse.json(status)));
}

function open() {
  return renderScreens({ "/settings/boards": SettingsBoards }, "/settings/boards");
}

async function row(name: string) {
  const list = await screen.findByRole("list", { name: "Job boards" });
  const item = within(list)
    .getAllByRole("listitem")
    .find((li) => within(li).queryByRole("heading", { name }));
  if (!item) throw new Error(`no row for ${name}`);
  return item;
}

// The status comes from GET /mail/status, so it can show a moment after the rows.
async function alertsLine(name: string, words: RegExp) {
  return within(await row(name)).findByText(words);
}

describe("Job boards page", () => {
  it("test_co_brd_01 lists every board from the book, each a list item with a heading", async () => {
    mailStatus({ ...NO_MAILBOX, can_connect: true });
    open();
    expect(await screen.findByRole("heading", { level: 1, name: "Job boards" })).toBeTruthy();
    const list = await screen.findByRole("list", { name: "Job boards" });
    const items = within(list).getAllByRole("listitem");
    expect(items.map((li) => within(li).getByRole("heading").textContent)).toEqual(ALL_BOARDS);
    expect(screen.getByText(/More boards are coming/)).toBeTruthy();
  });

  it("test_co_brd_01 says not connected for alert mails while Gmail is not connected", async () => {
    mailStatus({ ...NO_MAILBOX, can_connect: true });
    open();
    expect(
      await alertsLine(
        "Dice",
        /Job alert mails: Not connected\. Connect Gmail above, then job alerts from Dice in your Gmail become jobs/,
      ),
    ).toBeTruthy();
    expect(
      await alertsLine("LinkedIn", /Not connected\. .* job alerts from LinkedIn/),
    ).toBeTruthy();
  });

  it("test_co_brd_01 shows 'Not available yet' with no button or link where nothing is built", async () => {
    mailStatus(CONNECTED);
    open();
    for (const name of NO_ALERT_READER) {
      const item = await row(name);
      expect(item.textContent).toMatch(/Job alert mails: Not available yet/);
      expect(item.textContent).toMatch(/Your account: Not available yet/);
      expect(within(item).queryByRole("button")).toBeNull();
      expect(within(item).queryByRole("link")).toBeNull();
    }
    // Linking the board account itself is not built for any board yet.
    for (const name of ALL_BOARDS) {
      const item = await row(name);
      expect(item.textContent).toMatch(/Your account: Not available yet/);
      expect(within(item).queryByRole("button")).toBeNull();
    }
  });

  it("test_co_brd_01 shows the person's true Gmail status on boards whose alerts are read", async () => {
    mailStatus(CONNECTED);
    open();
    const line = await alertsLine("Indeed", /Job alert mails: Read from your Gmail\./);
    // Gmail being connected says nothing about whether the person gets this board's alerts.
    expect(line.textContent).toMatch(
      /When a job alert from Indeed arrives, each job in it becomes a job in CareerOS\. Set up alerts on Indeed to use this\./,
    );
    expect(line.textContent).not.toMatch(/Connected/);
    expect(await alertsLine("HiringCafe", /Set up alerts on HiringCafe to use this/)).toBeTruthy();
    expect(await alertsLine("Monster", /Set up alerts on Monster to use this/)).toBeTruthy();
  });

  it("test_co_brd_01 says paused while mail reading is paused", async () => {
    mailStatus({ ...CONNECTED, paused: true });
    open();
    expect(
      await alertsLine(
        "Glassdoor",
        /Job alert mails: Paused\. Mail reading is paused above, so job alerts from Glassdoor in your Gmail are not read\./,
      ),
    ).toBeTruthy();
  });

  it("test_co_brd_01 says stopped when Google removed the access", async () => {
    mailStatus({ ...CONNECTED, needs_reconnect: true });
    open();
    expect(
      await alertsLine(
        "ZipRecruiter",
        /Job alert mails: Stopped\. Google removed CareerOS's access to your Gmail, so job alerts from ZipRecruiter are not read\./,
      ),
    ).toBeTruthy();
  });

  it("test_co_brd_01 links LinkedIn to the real connections-file import", async () => {
    mailStatus(NO_MAILBOX);
    open();
    const link = within(await row("LinkedIn")).getByRole("link", {
      name: "Import your LinkedIn connections file",
    });
    expect(link.getAttribute("href")).toBe("/network/contacts");
  });

  it("test_co_brd_01 disconnects Gmail through the existing endpoint, and the rows follow", async () => {
    let status = CONNECTED;
    const deletes: string[] = [];
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(status)),
      http.delete("/api/v1/mail", ({ request }) => {
        deletes.push(new URL(request.url).search);
        status = { ...NO_MAILBOX, can_connect: true };
        return new HttpResponse(null, { status: 204 });
      }),
    );
    open();
    const mail = await screen.findByRole("region", { name: "Mail" });
    fireEvent.click(await within(mail).findByRole("button", { name: "Disconnect Gmail" }));
    fireEvent.click(within(mail).getByRole("button", { name: "Yes, disconnect" }));

    expect(await within(mail).findByRole("button", { name: "Connect Gmail" })).toBeTruthy();
    expect(deletes).toEqual(["?delete_data=false"]);
    expect(await alertsLine("Dice", /Job alert mails: Not connected/)).toBeTruthy();
  });
});
